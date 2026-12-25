import json

import httpx
import pytest
from conftest import picture

from rawmote.bridge import Bridge, BridgeError, parse_verdict

MODELS = ["gemini-3.1-pro", "gemini-3.5-flash-lite", "gemini-4-hydrogen"]


class FakeBridge:
    """A chat-completions endpoint. `pictures` decides whether images get through."""

    def __init__(self, pictures: bool = False):
        self.pictures = pictures
        self.broken: set[str] = set()
        self.asked: list[dict] = []
        self.verdict = '{"status": "working", "seen": "Steam at 62 %"}'

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers["authorization"] != "Bearer sk-omni-1":
            return httpx.Response(401, json={"detail": "bad key"})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": name} for name in MODELS]})
        body = json.loads(request.content)
        content = body["messages"][-1]["content"]
        has_picture = isinstance(content, list)
        if has_picture and not self.pictures:
            return httpx.Response(401, json={"detail": "Invalid or unauthorized API Key for account #1"})
        if has_picture and "Which number" in content[0]["text"]:
            return httpx.Response(200, json=reply(json.dumps({"number": self.number})))
        self.asked.append(body)
        if body["model"] in self.broken:
            return httpx.Response(502, json={"detail": "canned error"})
        return httpx.Response(200, json=reply(self.verdict))


def reply(text: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


@pytest.fixture
def fake(monkeypatch) -> FakeBridge:
    monkeypatch.setattr("rawmote.bridge.secrets.randbelow", lambda _: 3821)
    fake = FakeBridge()
    fake.number = "4821"
    return fake


@pytest.fixture
def bridge(rawmote, fake) -> Bridge:
    bridge = Bridge(rawmote.store, "http://bridge.test", httpx.MockTransport(fake))
    bridge.configure(key="sk-omni-1", models=MODELS)
    return bridge


@pytest.fixture
def ocr(monkeypatch) -> None:
    monkeypatch.setattr("rawmote.bridge.screens.read_text", lambda shot: "Steam\nDownloading 62 %")


async def test_pictures_are_sent_when_they_get_through(bridge, fake):
    fake.pictures = True
    verdict = await bridge.judge("Forza installs", [picture(), picture()], 30, "Steam at 41 %")
    assert (verdict.status, verdict.seen, verdict.method) == ("working", "Steam at 62 %", "picture")
    question, *images = fake.asked[0]["messages"][-1]["content"]
    assert "Forza installs" in question["text"]
    assert "Steam at 41 %" in question["text"]
    assert len(images) == 2


async def test_the_text_is_sent_when_pictures_do_not_get_through(bridge, fake, ocr):
    verdict = await bridge.judge("", [picture()], 0, None)
    assert verdict.method == "text"
    assert "Downloading 62 %" in fake.asked[0]["messages"][-1]["content"]
    assert bridge.sees_pictures is False


async def test_a_model_that_only_pretends_to_see_is_caught(bridge, fake, ocr):
    fake.pictures, fake.number = True, "1234"
    assert (await bridge.judge("", [picture()], 0, None)).method == "text"


async def test_other_models_step_in(bridge, fake, ocr):
    fake.broken = {"gemini-4-hydrogen", "gemini-3.1-pro"}
    assert (await bridge.judge("", [picture()], 0, None)).status == "working"
    assert [body["model"] for body in fake.asked] == ["gemini-4-hydrogen", "gemini-3.1-pro", "gemini-3.5-flash-lite"]


async def test_nonsense_counts_as_no_answer(bridge, fake, ocr):
    fake.verdict = "I think it might be done!"
    with pytest.raises(BridgeError, match="made no sense"):
        await bridge.judge("", [picture()], 0, None)


async def test_a_wrong_key_is_named(bridge):
    bridge.configure(key="wrong")
    with pytest.raises(BridgeError, match="key was not accepted"):
        await bridge.models()


async def test_an_address_that_names_its_version_is_used_as_it_is(rawmote):
    seen = []
    transport = httpx.MockTransport(lambda request: seen.append(str(request.url)) or httpx.Response(200, json={"data": []}))
    bridge = Bridge(rawmote.store, "", transport)
    bridge.configure(url="https://example.com/v1beta/openai/", key="k")
    await bridge.models()
    assert seen == ["https://example.com/v1beta/openai/models"]


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        ('{"status": "finished", "seen": "Installed"}', "finished"),
        ('```json\n{"status": "Working", "seen": "62 %"}\n```', "working"),
        ('Sure. {"status":"stuck","seen":"asks for a password"} Anything else?', "stuck"),
        ('{"note": 1} {"status": "unseen", "seen": null}', "unseen"),
    ],
)
def test_answers_are_read_generously(answer, status):
    assert parse_verdict(answer, "text").status == status


def test_what_it_saw_fits_into_a_sentence():
    assert parse_verdict('{"status": "finished", "seen": "Steam shows  the\\nPlay button."}', "text").seen == "Steam shows the Play button"


@pytest.mark.parametrize("answer", ["", "finished", '{"status": "done"}', '{"finished": true}', '{"status": "finished"'])
def test_but_never_guessed(answer):
    with pytest.raises(BridgeError):
        parse_verdict(answer, "text")
