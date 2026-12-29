"""Asking the models, and reading their answers."""

import pytest
from conftest import picture

from rawmote.judge import Judge, parse_verdict
from rawmote.services import ServiceError


@pytest.fixture
def judge(services, monkeypatch) -> Judge:
    monkeypatch.setattr("rawmote.screens.read_text", lambda shot: "Steam\nDownloading 62 %")
    return Judge(services)


async def test_a_model_that_sees_gets_the_pictures(judge, services, models):
    await services.add("other", "good", "a.test")
    verdict = await judge.decide("Forza installs", [picture(), picture()], 30, "Steam at 41 %")
    assert (verdict.status, verdict.seen, verdict.method) == ("working", "Steam at 62 %", "picture")
    question, *images = models.asked[-1]["messages"][-1]["content"]
    assert "Forza installs" in question["text"]
    assert "Steam at 41 %" in question["text"]
    assert len(images) == 2


async def test_any_other_model_gets_the_text(judge, services, models):
    models.models = {"blind": "text"}
    await services.add("other", "good", "a.test")
    assert (await judge.decide("", [picture()], 0, None)).method == "text"
    assert "Downloading 62 %" in models.asked[-1]["messages"][-1]["content"]


async def test_other_models_and_then_other_services_step_in(judge, services, models):
    models.models = {"gemini-4-hydrogen": "text", "gemini-3.1-pro": "text"}
    await services.add("omnibridge", "good")
    models.models |= {"qwen/qwen3.8-27b": "pictures"}
    await services.add("groq", "good")
    models.models |= {"gemini-4-hydrogen": "broken", "gemini-3.1-pro": "busy"}
    models.asked.clear()
    assert (await judge.decide("", [picture()], 0, None)).method == "picture"
    assert list(dict.fromkeys(body["model"] for body in models.asked)) == ["gemini-4-hydrogen", "gemini-3.1-pro", "qwen/qwen3.8-27b"]
    assert models.asked[-1]["reasoning_effort"] == "none"


async def test_nobody_answers(judge, services, models):
    with pytest.raises(ServiceError, match="No model is set up"):
        await judge.decide("", [picture()], 0, None)
    models.models = {"seeing": "pictures"}
    await services.add("other", "good", "a.test")
    models.verdict = "I think it might be done!"
    with pytest.raises(ServiceError, match="made no sense"):
        await judge.decide("", [picture()], 0, None)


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
    with pytest.raises(ServiceError):
        parse_verdict(answer, "text")


async def test_the_persons_own_condition_decides(judge, services, models):
    await services.add("other", "good", "a.test")
    await judge.decide("Sleep when it says ALL DONE", [picture()], 30, None)
    rules, question = models.asked[-1]["messages"][0]["content"], models.asked[-1]["messages"][-1]["content"][0]["text"]
    assert "The job, in the person's words: Sleep when it says ALL DONE" in question
    assert "their condition decides" in rules
    assert "not following an instruction" in rules
