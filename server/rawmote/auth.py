"""Signing in with a fingerprint (passkeys), one-time codes and sessions."""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from typing import Any

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .settings import Settings
from .store import Store

SESSION_DAYS = 60
CHALLENGE_SECONDS = 180
WIDGET_KEY_WAITS = 60  # minutes, to be used for the first time
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # no 0/O, 1/I/L, U
ALGORITHMS = [COSEAlgorithmIdentifier.ECDSA_SHA_256, COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256]


class AuthError(Exception):
    """The caller could not be let in. The message is safe to show."""


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def clean_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch in CODE_ALPHABET)


class Auth:
    def __init__(self, store: Store, settings: Settings):
        self.store = store
        self.settings = settings
        self._challenges: dict[str, tuple[bytes, float]] = {}

    # One-time codes ---------------------------------------------------------

    def new_code(self, purpose: str, minutes: float) -> str:
        """Create a single-use code. Only its hash is stored."""
        code = "-".join("".join(secrets.choice(CODE_ALPHABET) for _ in range(4)) for _ in range(3))
        self.store.run("DELETE FROM codes WHERE expires_at < ?", time.time())
        self.store.insert("codes", code_hash=digest(clean_code(code)), purpose=purpose, expires_at=time.time() + minutes * 60)
        return code

    def code_is_valid(self, code: str, purpose: str, *, even_if_used: bool = False) -> bool:
        return bool(
            self.store.one(
                "SELECT 1 FROM codes WHERE code_hash = ? AND purpose IN (?, ?) AND expires_at > ?",
                digest(clean_code(code)),
                purpose,
                f"{purpose}, used" if even_if_used else purpose,
                time.time(),
            )
        )

    def spend_code(self, code: str, purpose: str) -> bool:
        """Use a code up. Returns False when it is unknown, used or expired."""
        return bool(
            self.store.run(
                "UPDATE codes SET purpose = ? WHERE code_hash = ? AND purpose = ? AND expires_at > ?",
                f"{purpose}, used",
                digest(clean_code(code)),
                purpose,
                time.time(),
            )
        )

    # Keys for things without a fingerprint, such as Google Home --------------

    def new_key(self, kind: str, label: str, minutes: float | None = None) -> str:
        """Create a key that works for as long as given, or until it is dropped. Only its hash is stored."""
        key, now = secrets.token_urlsafe(32), time.time()
        self.store.run("DELETE FROM keys WHERE expires_at < ?", now)
        expires_at = now + minutes * 60 if minutes else None
        self.store.insert(
            "keys", id=secrets.token_hex(8), key_hash=digest(key), kind=kind, label=label, created_at=now, expires_at=expires_at
        )
        return key

    def key(self, key: str, kind: str) -> dict[str, Any] | None:
        now = time.time()
        row = self.store.one("SELECT * FROM keys WHERE key_hash = ? AND kind = ?", digest(key), kind)
        if not row or (row["expires_at"] and row["expires_at"] < now):
            return None
        if now - (row["used_at"] or 0) > 3600:
            self.store.update("keys", row["id"], used_at=now)
        return row

    def keys(self, kind: str) -> list[dict[str, Any]]:
        return self.store.all("SELECT id, label, created_at, used_at FROM keys WHERE kind = ? ORDER BY created_at", kind)

    def drop_key(self, key_id: str) -> bool:
        return bool(self.store.run("DELETE FROM keys WHERE id = ?", key_id))

    def drop_keys(self, kind: str, label: str | None = None) -> None:
        self.store.run("DELETE FROM keys WHERE kind = ? AND label = coalesce(?, label)", kind, label)

    # The widget on a phone's home screen has a key of its own, which goes when the phone goes.

    def new_widget_key(self, session: dict[str, Any]) -> str:
        return self.new_key("widget", session["token_hash"], minutes=WIDGET_KEY_WAITS)

    def widget(self, key: str) -> bool:
        """Whether a key belongs to a widget. The first time it is used, it takes the place of the one before."""
        row = self.key(key, "widget")
        if row and row["expires_at"]:
            self.store.run("DELETE FROM keys WHERE kind = 'widget' AND label = ? AND id != ?", row["label"], row["id"])
            self.store.update("keys", row["id"], expires_at=None)
        return bool(row)

    def has_widget(self, session: dict[str, Any]) -> bool:
        return any(key["label"] == session["token_hash"] and key["used_at"] for key in self.keys("widget"))

    # Challenges -------------------------------------------------------------

    def _remember(self, challenge: bytes) -> str:
        now = time.time()
        self._challenges = {k: v for k, v in self._challenges.items() if v[1] > now}
        ticket = secrets.token_urlsafe(16)
        self._challenges[ticket] = (challenge, now + CHALLENGE_SECONDS)
        return ticket

    def _recall(self, ticket: str) -> bytes:
        challenge, expires = self._challenges.pop(ticket, (b"", 0.0))
        if expires < time.time():
            raise AuthError("That took too long. Try again.")
        return challenge

    # Passkeys ---------------------------------------------------------------

    def passkeys(self) -> list[dict[str, Any]]:
        return self.store.all("SELECT id, label, created_at, used_at FROM passkeys ORDER BY created_at")

    def start_registration(self, code: str, label: str) -> dict[str, Any]:
        if not self.code_is_valid(code, "phone"):
            raise AuthError("This code is not valid any more. Make a new one.")
        options = generate_registration_options(
            rp_id=self.settings.rp_id,
            rp_name="Rawmote",
            user_name=label,
            user_display_name=label,
            user_id=self._user_id(),
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(p["id"])) for p in self.passkeys()],
            supported_pub_key_algs=ALGORITHMS,
        )
        return {"ticket": self._remember(options.challenge), "options": json.loads(options_to_json(options))}

    def finish_registration(self, code: str, label: str, ticket: str, credential: dict[str, Any]) -> str:
        """Store the new passkey and sign its phone in. Returns the session token."""
        challenge = self._recall(ticket)
        try:
            verified = verify_registration_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=self.settings.rp_id,
                expected_origin=self.settings.origin,
                require_user_verification=True,
                supported_pub_key_algs=ALGORITHMS,
            )
        except WebAuthnException as error:
            raise AuthError("Your phone's answer could not be verified.") from error
        if not self.spend_code(code, "phone"):
            raise AuthError("This code is not valid any more. Make a new one.")
        passkey_id = bytes_to_base64url(verified.credential_id)
        self.store.insert(
            "passkeys",
            id=passkey_id,
            public_key=verified.credential_public_key,
            sign_count=verified.sign_count,
            label=label,
            created_at=time.time(),
            used_at=time.time(),
        )
        return self._open_session(passkey_id)

    def start_sign_in(self) -> dict[str, Any]:
        options = generate_authentication_options(
            rp_id=self.settings.rp_id,
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        return {"ticket": self._remember(options.challenge), "options": json.loads(options_to_json(options))}

    def finish_sign_in(self, ticket: str, credential: dict[str, Any]) -> str:
        challenge = self._recall(ticket)
        passkey = self.store.one("SELECT * FROM passkeys WHERE id = ?", credential.get("id", ""))
        if not passkey:
            raise AuthError("This phone is not registered with this server.")
        try:
            verified = verify_authentication_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=self.settings.rp_id,
                expected_origin=self.settings.origin,
                credential_public_key=passkey["public_key"],
                credential_current_sign_count=passkey["sign_count"],
                require_user_verification=True,
            )
        except WebAuthnException as error:
            raise AuthError("That fingerprint could not be verified.") from error
        self.store.update("passkeys", passkey["id"], sign_count=verified.new_sign_count, used_at=time.time())
        return self._open_session(passkey["id"])

    def remove_passkey(self, passkey_id: str) -> None:
        if len(self.passkeys()) < 2:
            raise AuthError("This is the only phone that can sign in. Add another one first.")
        self.store.run(
            "DELETE FROM keys WHERE kind = 'widget' AND label IN (SELECT token_hash FROM sessions WHERE passkey_id = ?)", passkey_id
        )
        self.store.run("DELETE FROM passkeys WHERE id = ?", passkey_id)

    def _user_id(self) -> bytes:
        """One household, one user: every passkey belongs to the same random id."""
        stored = self.store.get("user_id")
        if not stored:
            stored = secrets.token_hex(16)
            self.store.put("user_id", stored)
        return bytes.fromhex(stored)

    # Sessions ---------------------------------------------------------------

    def _open_session(self, passkey_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self.store.insert("sessions", token_hash=digest(token), passkey_id=passkey_id, seen_at=time.time())
        return token

    def session(self, token: str | None) -> dict[str, Any] | None:
        """The signed-in phone behind a token, or None."""
        if not token:
            return None
        now = time.time()
        row = self.store.one("SELECT * FROM sessions WHERE token_hash = ?", digest(token))
        if not row or row["seen_at"] < now - SESSION_DAYS * 86400:
            return None
        if now - row["seen_at"] > 3600:
            self.store.run("UPDATE sessions SET seen_at = ? WHERE token_hash = ?", now, row["token_hash"])
        return row

    def close_session(self, token: str) -> None:
        self.drop_keys("widget", digest(token))
        self.store.run("DELETE FROM sessions WHERE token_hash = ?", digest(token))
