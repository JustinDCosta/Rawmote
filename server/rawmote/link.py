"""The door for the computers: installing, pairing and the permanent connection.

It listens on the home network with its own certificate. Computers do not trust it because
of a certificate authority but because the install command carries the certificate's
fingerprint, so nobody else on the network can pose as this server.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import ipaddress
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field
from webauthn.helpers import bytes_to_base64url, decode_credential_public_key
from webauthn.helpers.decode_credential_public_key import DecodedEC2PublicKey

from .computers import Link

if TYPE_CHECKING:
    from .app import Rawmote

log = logging.getLogger(__name__)

PROGRAM_FILES = ("RawmoteAgent.exe", "RawmoteUnlock.dll", "uninstall.ps1")
EXPIRED = "\ufeffWrite-Host 'This install command has expired. Make a new one in Rawmote.' -ForegroundColor Yellow\r\n"


@dataclass(frozen=True)
class Certificate:
    cert_file: Path
    key_file: Path
    key_pin: str  # base64 SHA-256 of the public key, the form curl understands
    fingerprint: str  # hex SHA-256 of the certificate, checked by the agent


def certificate(folder: Path, address: str) -> Certificate:
    """Load this server's certificate, creating it on the first start."""
    cert_file, key_file = folder / "link-cert.pem", folder / "link-key.pem"
    if not (cert_file.exists() and key_file.exists()):
        folder.mkdir(parents=True, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Rawmote")])
        now = datetime.datetime.now(datetime.UTC)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365 * 20))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]), critical=False)
            .sign(key, hashes.SHA256())
        )
        with os.fdopen(os.open(key_file, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "wb") as out:
            out.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    cert = x509.load_pem_x509_certificate(cert_file.read_bytes())
    public = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return Certificate(
        cert_file,
        key_file,
        base64.b64encode(hashlib.sha256(public).digest()).decode(),
        cert.fingerprint(hashes.SHA256()).hex(),
    )


class Pairing(BaseModel):
    code: str = Field(max_length=40)
    name: str = Field(min_length=1, max_length=60)
    macs: list[str] = Field(max_length=8)


def build(rawmote: Rawmote) -> FastAPI:
    app = FastAPI(title="Rawmote link", docs_url=None, redoc_url=None, openapi_url=None)
    computers, auth, settings = rawmote.computers, rawmote.auth, rawmote.settings

    def computer(authorization: str = Header("")) -> dict[str, Any]:
        row = computers.by_token(authorization.removeprefix("Bearer "))
        if not row:
            raise HTTPException(401)
        return row

    @app.get("/install/{code}", response_class=PlainTextResponse)
    async def installer(code: str) -> str:
        # Running the same command again must work, in case the first try stopped halfway.
        if not auth.code_is_valid(code, "computer", even_if_used=True):
            return EXPIRED
        cert = rawmote.certificate
        values = {"@SERVER@": settings.link_url, "@PIN@": cert.key_pin, "@FINGERPRINT@": cert.fingerprint, "@CODE@": code}
        for name in PROGRAM_FILES:
            values[f"@HASH:{name}@"] = hashlib.sha256((settings.laptop_dir / name).read_bytes()).hexdigest()
        script = (settings.laptop_dir / "install.ps1").read_text("utf-8-sig")
        for mark, value in values.items():
            script = script.replace(mark, value)
        return "\ufeff" + script  # Windows PowerShell reads a file without this mark as ANSI

    @app.get("/files/{name}")
    async def program_file(name: str) -> FileResponse:
        if name not in PROGRAM_FILES:
            raise HTTPException(404)
        return FileResponse(settings.laptop_dir / name)

    @app.post("/pair")
    async def pair(body: Pairing) -> dict[str, str]:
        if not auth.spend_code(body.code, "computer"):
            raise HTTPException(403, "This install command was already used or has expired. Make a new one in Rawmote.")
        try:
            computer_id, token = computers.add(body.name, body.macs)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        rawmote.store.log("computer", f"{body.name} added", computer_id)
        return {"id": computer_id, "token": token}

    @app.get("/phones")
    async def phones(_: dict = Depends(computer)) -> dict[str, Any]:
        """The phones that can sign in, for the computer to choose which ones may unlock it."""
        known = []
        for row in auth.passkeys():
            key = decode_credential_public_key(rawmote.store.one("SELECT public_key FROM passkeys WHERE id = ?", row["id"])["public_key"])
            if isinstance(key, DecodedEC2PublicKey):
                known.append({"id": row["id"], "label": row["label"], "x": bytes_to_base64url(key.x), "y": bytes_to_base64url(key.y)})
        return {"origin": settings.origin, "rpId": settings.rp_id, "phones": known}

    @app.websocket("/link")
    async def connection(socket: WebSocket) -> None:
        row = computers.by_token(socket.headers.get("authorization", "").removeprefix("Bearer "))
        if not row:
            await socket.close(4401)
            return
        await socket.accept()
        link = Link(row["id"], socket.send_json)
        log.info("%s connected", row["name"])
        attaching = None
        try:
            computers.heard(link, await socket.receive_json())
            # Listeners ask the computer things, so they must not hold up reading its answers.
            attaching = rawmote.background(computers.attach(link))
            while True:
                computers.heard(link, await socket.receive_json())
        except (WebSocketDisconnect, ValueError, KeyError):
            pass
        finally:
            if attaching:
                attaching.cancel()
            computers.detach(link)
            log.info("%s disconnected", row["name"])

    return app
