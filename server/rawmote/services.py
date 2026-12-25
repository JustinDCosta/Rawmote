"""The model services Rawmote may show a screen to, in the order they get asked.

All of them speak the common chat-completions format. Whether a model really receives
pictures is not something every service tells, so Rawmote finds out by itself.
"""

from __future__ import annotations

import base64
import logging
import re
import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from fnmatch import fnmatch
from typing import Any
from urllib.parse import urlsplit

import httpx

from . import screens
from .store import Store

log = logging.getLogger(__name__)

Service = dict[str, Any]


@dataclass(frozen=True)
class Kind:
    name: str
    note: str
    url: str = ""
    key_page: str = ""
    # Models worth trying, best first. The names change every few months, so the last pattern is a wide one.
    prefer: tuple[str, ...] = ("*",)
    # Further fields for requests to models with such a name.
    extras: dict[str, dict[str, Any]] = field(default_factory=dict)
    most_pictures: int = 8


KINDS = {
    "google": Kind(
        name="Google AI Studio",
        note="Free, and good at reading screens. The best choice for most.",
        url="https://generativelanguage.googleapis.com/v1beta/openai",
        key_page="https://aistudio.google.com/apikey",
        prefer=("gemini-3.8-flash", "gemini-helium", "gemini-*-flash", "gemini-*-flash-lite", "gemini-*"),
    ),
    "groq": Kind(
        name="Groq",
        note="Free and very fast.",
        url="https://api.groq.com/openai/v1",
        key_page="https://console.groq.com/keys",
        prefer=("qwen/qwen3.8-27b", "qwen/*", "*"),
        # Thinking aloud would use up the free tokens of a minute.
        extras={"qwen/*": {"reasoning_effort": "none", "reasoning_format": "hidden", "max_completion_tokens": 400}},
        most_pictures=3,
    ),
    "openrouter": Kind(
        name="OpenRouter",
        note="Free models from several makers, 50 questions a day. Some makers keep what they are shown.",
        url="https://openrouter.ai/api/v1",
        key_page="https://openrouter.ai/settings/keys",
        prefer=("nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-31b-it:free", "*:free"),
    ),
    "omnibridge": Kind(
        name="OmniBridge",
        note="Your own gateway to different models. Keys are made there, under Keys.",
        prefer=("gemini-4-hydrogen", "gemini-3.1-pro", "gemini-3.5-flash-lite"),
    ),
    "other": Kind(
        name="",
        note="Ollama on your own computer, or anything else with a chat-completions API.",
        prefer=("*vision*", "*vl*", "*"),
    ),
}

# Models that do something else than answer questions about a picture.
UNFIT = re.compile(r"embed|whisper|tts|audio|image|veo|lyria|guard|rerank|moderation|speech|live|aqa|robotics|research")
MODELS_TRIED = 4
MODELS_PER_LOOK = 3
CHECK_LASTS = 24 * 3600
FAILED_CHECK_LASTS = 3600


class ServiceError(Exception):
    """The model could not be asked. The message is safe to show."""


class LimitReached(ServiceError):
    """Asked too often for now, which says nothing about what the model can do."""


class Services:
    PATIENCE = 150  # seconds for the first choice; the others answer quickly or not at all
    FALLBACK_PATIENCE = 60

    def __init__(self, store: Store, bridge_url: str, transport: httpx.AsyncBaseTransport | None = None):
        self.store = store
        self.bridge_url = bridge_url
        self._transport = transport
        self._carry_over()

    def _carry_over(self) -> None:
        """Before there were several services, OmniBridge had two settings of its own."""
        old = self.store.get("bridge")
        if old and old.get("key"):
            name = KINDS["omnibridge"].name
            kept = {"url": self.bridge_url, "model": KINDS["omnibridge"].prefer[0], "models": [], **old}
            self._save([*self.all(), {"id": secrets.token_hex(4), "kind": "omnibridge", "name": name, "pictures": {}, **kept}])
        for key in ("bridge", "bridge_pictures"):
            self.store.run("DELETE FROM settings WHERE key = ?", key)

    # The list ---------------------------------------------------------------

    def all(self) -> list[Service]:
        return self.store.get("services", [])

    def get(self, service_id: str) -> Service:
        for service in self.all():
            if service["id"] == service_id:
                return service
        raise KeyError(service_id)

    def _save(self, services: list[Service]) -> None:
        self.store.put("services", services)

    @property
    def ready(self) -> bool:
        return bool(self.all())

    def offers(self) -> list[dict[str, Any]]:
        """What can be added."""
        return [
            {"kind": kind, "name": k.name, "note": k.note, "keyPage": k.key_page, "url": self.bridge_url if kind == "omnibridge" else k.url}
            for kind, k in KINDS.items()
        ]

    def view(self, service: Service) -> dict[str, Any]:
        known = service["pictures"].get(service["model"])
        return {
            "id": service["id"],
            "kind": service["kind"],
            "name": service["name"],
            "model": service["model"],
            "seesPictures": known["value"] if known else None,
        }

    def details(self, service_id: str) -> dict[str, Any]:
        service = self.get(service_id)
        return {**self.view(service), "url": service["url"], "models": service["models"], "hasKey": bool(service["key"])}

    async def add(self, kind: str, key: str, url: str = "") -> str:
        """Save a service, but only once one of its models has answered."""
        url = url.strip() or (self.bridge_url if kind == "omnibridge" else KINDS[kind].url)
        if not url:
            raise ServiceError("Which address does it have?")
        url = url if "://" in url else f"http://{url}"
        name = KINDS[kind].name or urlsplit(url).netloc
        service = {"id": secrets.token_hex(4), "kind": kind, "name": name, "url": url, "key": key.strip(), "pictures": {}}
        await self._settle(service)
        self._save([*self.all(), service])
        return service["id"]

    async def change(self, service_id: str, *, key: str | None = None, model: str | None = None, url: str | None = None) -> None:
        """Save other values, but only once they work. Without any, it is a new test of what is there."""
        service = {**self.get(service_id), "pictures": {}}
        model = model or service["model"]
        if url and url.strip() != service["url"]:
            service["url"], model = url.strip(), None  # another place has other models
        if key and key.strip():
            service["key"] = key.strip()
        await self._settle(service, model)
        self._save([service if other["id"] == service_id else other for other in self.all()])

    def put_first(self, service_id: str) -> None:
        first = self.get(service_id)
        self._save([first, *(service for service in self.all() if service["id"] != service_id)])

    def remove(self, service_id: str) -> None:
        self._save([service for service in self.all() if service["id"] != service_id])

    async def _settle(self, service: Service, model: str | None = None) -> None:
        """Find out which models there are and pick one that works, best of all one that sees."""
        service["models"] = await self._models(service)
        reading, problem = None, ServiceError(f"{service['name']} offers no model that fits.")
        for name in [model] if model else self._best(service)[:MODELS_TRIED]:
            try:
                if await self.sees(service, name):
                    service["model"] = name
                    return
                if not reading:
                    await self.ask(service, name, "", "Reply with the word ready.", self.FALLBACK_PATIENCE)
                    reading = name
            except ServiceError as error:
                problem = error
        if not reading:
            raise problem
        service["model"] = reading

    @staticmethod
    def _best(service: Service) -> list[str]:
        """Its models worth trying, best first and newest first."""
        newest = sorted(service["models"], reverse=True)
        matches = [name for pattern in KINDS[service["kind"]].prefer for name in newest if fnmatch(name, pattern)]
        return list(dict.fromkeys(matches))

    def chain(self) -> Iterator[tuple[Service, str]]:
        """Whom to ask, one after the other, until somebody answers."""
        for service in self.all():
            others = [name for name in self._best(service) if name != service["model"]]
            for model in [service["model"], *others][:MODELS_PER_LOOK]:
                yield service, model

    # Requests ---------------------------------------------------------------

    def _client(self, service: Service, timeout: float) -> httpx.AsyncClient:
        url = service["url"].rstrip("/")
        return httpx.AsyncClient(
            base_url=url if url.endswith(("/v1", "/openai")) else f"{url}/v1",
            headers={"Authorization": f"Bearer {service['key']}"} if service["key"] else {},
            timeout=httpx.Timeout(timeout, connect=10),
            transport=self._transport,
        )

    async def _models(self, service: Service) -> list[str]:
        name = service["name"]
        try:
            async with self._client(service, 15) as client:
                response = await client.get("models")
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise ServiceError(f"{name} is not answering.") from error
        if response.status_code in (400, 401, 403):
            raise ServiceError(f"{name} did not accept the key.")
        try:
            return sorted(entry["id"].removeprefix("models/") for entry in response.raise_for_status().json()["data"] if _fits(entry))
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ServiceError("Something answers at that address, but it has no chat-completions API.") from error

    async def ask(self, service: Service, model: str, rules: str, content: Any, patience: float) -> str:
        name = service["name"]
        messages = [{"role": "user", "content": content}]
        if rules:
            messages.insert(0, {"role": "system", "content": rules})
        request = {"model": model, "messages": messages, "stream": False}
        extras = next((more for pattern, more in KINDS[service["kind"]].extras.items() if fnmatch(model, pattern)), {})
        try:
            async with self._client(service, patience) as client:
                response = await client.post("chat/completions", json=request | extras)
                if response.status_code == 400 and extras:  # they come and go with the models
                    response = await client.post("chat/completions", json=request)
        except httpx.TimeoutException as error:
            raise ServiceError(f"{name} took too long.") from error
        except httpx.HTTPError as error:
            raise ServiceError(f"{name} is not answering.") from error
        if response.status_code == 429:
            raise LimitReached(f"{name} allows no more questions for now.")
        if response.status_code == 401:
            raise ServiceError(f"{name} did not accept the key.")
        if response.status_code != 200:
            log.info("%s, %s answered %s: %s", name, model, response.status_code, response.text[:300])
            raise ServiceError(f"{name} answered with an error ({response.status_code}). {_reason(response)}".strip())
        try:
            return response.json()["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ServiceError(f"{name} sent an empty answer.") from error

    async def sees(self, service: Service, model: str) -> bool:
        """Show the model a random number. Only one that really sees it can read it back."""
        known = service["pictures"].get(model)
        if known and time.time() < known["until"]:
            return known["value"]
        number = str(secrets.randbelow(9000) + 1000)
        question = [
            {"type": "text", "text": 'Which number is in the picture? Reply with {"number": "..."}.'},
            picture(screens.number_card(number)),
        ]
        lasts = CHECK_LASTS
        try:
            value = number in await self.ask(service, model, "", question, self.FALLBACK_PATIENCE)
        except LimitReached:
            raise
        except ServiceError as error:
            log.info("%s does not take pictures: %s", model, error)
            value, lasts = False, FAILED_CHECK_LASTS
        self._note(service, model, {"value": value, "until": time.time() + lasts})
        return value

    def _note(self, service: Service, model: str, pictures: dict[str, Any]) -> None:
        """Remember it here and in the saved list, which may have changed in the meantime."""
        services = self.all()
        for known in (service, *(other for other in services if other["id"] == service["id"])):
            known["pictures"][model] = pictures
        self._save(services)


def picture(jpeg: bytes) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}


def _fits(entry: dict[str, Any]) -> bool:
    takes = (entry.get("architecture") or {}).get("input_modalities")
    return "image" in takes if takes else not UNFIT.search(entry["id"].lower())


def _reason(response: httpx.Response) -> str:
    """What the service itself says about an error."""
    try:
        error = response.json()["error"]
        return str(error["message"] if isinstance(error, dict) else error)[:200]
    except (ValueError, KeyError, TypeError):
        return ""
