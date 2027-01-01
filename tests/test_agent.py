import threading
import time

import pytest

from config import settings
from conftest import calls, text
from core.agent import IRISAgent
from core.llm import Cancelled, LLMError


def finished(body):
    return body["messages"][-1]["role"] != "user" or "Screen after" in str(body["messages"][-1])


def test_answer_streams_and_sees_the_screen(provider, desktop):
    provider.script = lambda body: text("Hello there")
    seen = []
    assert IRISAgent().run("hi", on_text=seen.append) == "Hellothere"
    assert seen == ["Hello", "there"]
    content = provider.requests[0]["messages"][-1]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert len(provider.requests) == 1


def test_batch_runs_in_one_turn_with_mapped_coordinates(provider, desktop):
    provider.script = lambda body: text("done") if finished(body) else calls(
        ("click_many", {"points": [{"x": 0, "y": 0}, {"x": 500, "y": 500}], "hold": "ctrl"}),
        ("click", {"x": 1000, "y": 1000, "count": 2}),
        ("type_text", {"text": "héllo"}))
    IRISAgent().run("go")
    assert desktop == [
        ("click_many", [(100, 0), (1100, 500)], "left", "ctrl"),
        ("click", 2099, 999, "left", 2),
        ("type_text", "héllo"),
    ]
    assert len(provider.requests) == 2


def test_pixel_coordinates(provider, desktop, monkeypatch):
    monkeypatch.setattr(settings, "coordinates", "pixels")
    provider.script = lambda body: text("done") if finished(body) else calls(("click", {"x": 500, "y": 250}))
    IRISAgent().run("go")
    assert desktop == [("click", 1100, 500, "left", 1)]


@pytest.mark.parametrize("approve, expected", [(True, 1), (False, 0), (None, 0)])
def test_every_action_mode_needs_approval(provider, desktop, monkeypatch, approve, expected):
    monkeypatch.setattr(settings, "confirm", "every action")
    provider.script = lambda body: text("done") if finished(body) else calls(("click", {"x": 1, "y": 1}))
    IRISAgent(on_confirm=None if approve is None else lambda action: approve).run("go")
    assert len(desktop) == expected


def test_refusal_or_error_skips_rest_of_batch(provider, desktop):
    for first in (("confirm_action", {"action": "send"}), ("click", {"x": 1})):
        provider.script = lambda body: text("ok") if finished(body) else calls(
            first, ("press_key", {"key": "enter"}))
        IRISAgent(on_confirm=lambda action: False).run("send it")
    assert desktop == []


def test_read_only_mode_cannot_act(provider, desktop):
    provider.script = lambda body: text("ok") if finished(body) else calls(("click", {"x": 1, "y": 1}))
    IRISAgent(control=False).run("go")
    assert desktop == []


def test_stop_is_immediate_while_model_is_silent(provider, desktop):
    provider.script = lambda body: text("late", delay=3)
    agent = IRISAgent()
    threading.Timer(0.3, agent.cancel).start()
    started = time.monotonic()
    with pytest.raises(Cancelled):
        agent.run("go")
    assert time.monotonic() - started < 1


def test_old_screenshots_are_dropped(provider, desktop):
    provider.script = lambda body: (text("done") if len(provider.requests) > 5
                                    else calls(("click", {"x": 1, "y": 1})))
    IRISAgent().run("go")
    assert str(provider.requests[-1]).count("data:image") == 2


def test_step_limit(provider, desktop, monkeypatch):
    monkeypatch.setattr(settings, "max_steps", 5)
    provider.script = lambda body: calls(("click", {"x": 1, "y": 1}))
    assert "5-step limit" in IRISAgent().run("go")


def test_failed_run_keeps_history_clean(provider, desktop):
    provider.script = lambda body: (401, "bad key", 0)
    agent = IRISAgent()
    with pytest.raises(LLMError, match="bad key"):
        agent.run("go")
    assert agent.history == []
