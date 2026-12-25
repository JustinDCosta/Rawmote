"""Adding and choosing model services."""

import time

import httpx
import pytest

from rawmote.services import KINDS, ServiceError, Services


async def test_a_service_is_saved_with_a_model_that_sees(services, models):
    service_id = await services.add("other", "good", "http://box.test:11434")
    assert services.details(service_id) == {
        "id": service_id,
        "kind": "other",
        "name": "box.test:11434",
        "url": "http://box.test:11434",
        "model": "seeing",
        "models": ["blind", "seeing"],
        "seesPictures": True,
        "hasKey": True,
    }
    assert models.addresses[0] == "http://box.test:11434/v1/models"


async def test_without_one_that_sees_it_takes_one_that_reads(services, models):
    models.models = {"pretender": "wrong number", "zz-broken": "broken"}
    details = services.details(await services.add("other", "good", "box.test"))
    assert (details["model"], details["seesPictures"]) == ("pretender", False)


@pytest.mark.parametrize(
    ("key", "skills", "message"),
    [
        ("bad", {"seeing": "pictures"}, "Groq did not accept the key."),
        ("good", {"one": "broken"}, "Groq answered with an error (502). one is broken"),
        ("good", {"one": "busy"}, "Groq allows no more questions for now."),
        ("good", {"whisper-large": "text"}, "Groq offers no model that fits."),
    ],
)
async def test_what_does_not_work_is_explained_and_not_saved(services, models, key, skills, message):
    models.models = skills
    with pytest.raises(ServiceError) as caught:
        await services.add("groq", key)
    assert str(caught.value) == message
    assert not services.ready


async def test_a_wrong_key_is_noticed_even_if_the_list_is_open_to_anybody(services, models):
    models.open_list, models.models = True, {"some/model:free": "pictures"}
    with pytest.raises(ServiceError, match="OpenRouter did not accept the key"):
        await services.add("openrouter", "bad")
    assert not services.ready


async def test_the_best_and_newest_models_are_tried_first(services, models):
    names = [
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-4-pro",
        "gemini-3.8-flash",
        "text-embedding-005",
        "gemini-3.8-flash-image",
    ]
    models.models = dict.fromkeys(names, "pictures")
    models.listed = lambda: [f"models/{name}" for name in names]
    service_id = await services.add("google", "good")
    assert services.get(service_id)["model"] == "gemini-3.8-flash"
    assert [model for _, model in services.chain()] == ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]
    assert "gemini-3.8-flash-image" not in services.get(service_id)["models"], "it paints instead of answering"
    assert models.addresses[0] == "https://generativelanguage.googleapis.com/v1beta/openai/models"


async def test_a_list_that_says_what_goes_in_is_believed(services, models):
    models.models = {"a/image-reader:free": "pictures", "b/writer:free": "text"}
    models.listed = lambda: [
        {"id": "a/image-reader:free", "architecture": {"input_modalities": ["text", "image"]}},
        {"id": "b/writer:free", "architecture": {"input_modalities": ["text"]}},
    ]
    assert services.get(await services.add("openrouter", "good"))["models"] == ["a/image-reader:free"]


async def test_special_fields_are_dropped_when_they_are_not_understood(services, models):
    models.models = {"qwen/qwen3.8-27b": "pictures"}
    picky = lambda request: httpx.Response(400) if b"reasoning_effort" in request.content else models(request)  # noqa: E731
    services._transport = httpx.MockTransport(picky)
    assert services.details(await services.add("groq", "good"))["seesPictures"]
    assert "reasoning_effort" not in models.asked[-1]


async def test_a_service_without_a_key(services, models):
    models.key = None
    assert not services.details(await services.add("other", "", "http://localhost:11434/v1"))["hasKey"]


async def test_the_order_is_the_order_of_asking(services, models):
    first, second = await services.add("other", "good", "a.test"), await services.add("other", "good", "b.test")
    services.put_first(second)
    assert [service["id"] for service in services.all()] == [second, first]
    services.remove(second)
    assert [service["id"] for service in services.all()] == [first]
    with pytest.raises(KeyError):
        services.get(second)


async def test_changes_only_stay_if_they_work(services, models):
    service_id = await services.add("other", "good", "a.test")
    with pytest.raises(ServiceError, match="did not accept the key"):
        await services.change(service_id, key="bad")
    with pytest.raises(ServiceError, match="gone is missing"):
        await services.change(service_id, model="gone")
    assert (services.get(service_id)["key"], services.get(service_id)["model"]) == ("good", "seeing")
    await services.change(service_id, model="blind")
    assert services.details(service_id)["seesPictures"] is False
    models.models = {"other-vision": "pictures"}
    await services.change(service_id, url="http://b.test", model="blind")
    assert services.get(service_id)["model"] == "other-vision", "another place has other models"


async def test_the_picture_check_is_repeated_now_and_then(services, models, monkeypatch):
    service = services.get(await services.add("other", "good", "a.test"))
    models.asked.clear()
    assert await services.sees(service, "seeing")
    assert not models.asked
    now = time.time()
    monkeypatch.setattr("rawmote.services.time.time", lambda: now + 25 * 3600)
    models.models["seeing"] = "wrong number"
    assert not await services.sees(services.get(service["id"]), "seeing")


def test_the_settings_of_the_first_version_are_carried_over(rawmote):
    rawmote.store.put("bridge", {"url": "http://bridge.test", "key": "good", "model": "gemini-3.1-pro", "models": ["gemini-3.1-pro"]})
    rawmote.store.put("bridge_pictures", {"value": True, "at": 1})
    services = Services(rawmote.store, "http://127.0.0.1:18473")
    (service,) = services.all()
    assert services.details(service["id"]) == {
        "id": service["id"],
        "kind": "omnibridge",
        "name": "OmniBridge",
        "url": "http://bridge.test",
        "model": "gemini-3.1-pro",
        "models": ["gemini-3.1-pro"],
        "seesPictures": None,
        "hasKey": True,
    }
    assert rawmote.store.get("bridge") is None
    assert Services(rawmote.store, "").all() == [service], "and only once"


def test_what_can_be_added(services):
    offers = {offer["kind"]: offer for offer in services.offers()}
    assert list(offers) == list(KINDS)
    assert offers["groq"]["keyPage"].startswith("https://console.groq.com")
    assert offers["omnibridge"]["url"] == "http://127.0.0.1:18473"
