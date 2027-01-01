import pytest

from conftest import text
from core.llm import LLMError, _Assembler, get_llm, user_message, uses_pixels


def test_rejected_reasoning_is_dropped(provider):
    provider.script = lambda body: ((400, "reasoning_effort not supported", 0)
                                    if "reasoning_effort" in body else text("fine"))
    for _ in range(2):
        assert get_llm().complete([user_message("hi")])["content"] == "fine"
    assert ["reasoning_effort" in r for r in provider.requests] == [True, False, False]


def test_retries_when_busy(provider):
    provider.script = lambda body: (503, "busy", 0) if len(provider.requests) < 2 else text("ok")
    assert get_llm().complete([user_message("hi")])["content"] == "ok"


def test_bad_key_is_not_retried(provider):
    provider.script = lambda body: (401, "bad key", 0)
    with pytest.raises(LLMError, match="bad key"):
        get_llm().complete([user_message("hi")])
    assert len(provider.requests) == 1


def test_split_arguments_and_vendor_extras_survive():
    a = _Assembler()
    extra = {"google": {"thought_signature": "abc"}}
    a.add({"tool_calls": [{"index": 0, "id": "1", "extra_content": extra,
                           "function": {"name": "click", "arguments": '{"x":'}}]})
    a.add({"tool_calls": [{"index": 0, "function": {"arguments": "1}"}}]})
    a.add({"tool_calls": [{"index": 0, "id": "2", "function": {"name": "wait"}}]})
    first, second = a.message()["tool_calls"]
    assert first["function"] == {"name": "click", "arguments": '{"x":1}'}
    assert first["extra_content"] == extra
    assert second["function"] == {"name": "wait", "arguments": "{}"}


def test_coordinate_style_by_model(monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "coordinates", "auto")
    assert not uses_pixels("gemini-3.8-flash")
    assert uses_pixels("claude-haiku-5-5")
