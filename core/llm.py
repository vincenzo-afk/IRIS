"""
IRIS — Provider-neutral model client
=====================================
Nearly every AI provider accepts OpenAI-style /chat/completions requests, so
one small streaming client covers them all, hosted or local.
"""

import base64
import json
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

import httpx

from config import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Provider:
    base_url: str
    key_env: str = ""          # blank = no key needed
    model: str = ""            # blank = the user picks one (Settings > Load models)


PROVIDERS: Dict[str, Provider] = {
    "Gemini": Provider("https://generativelanguage.googleapis.com/v1beta/openai",
                       "GEMINI_API_KEY", "gemini-3.8-flash"),
    "OpenAI": Provider("https://api.openai.com/v1", "OPENAI_API_KEY", "gpt-6-luna"),
    "Anthropic": Provider("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY", "claude-haiku-5-5"),
    "OpenRouter": Provider("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "Groq": Provider("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "Mistral": Provider("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "xAI": Provider("https://api.x.ai/v1", "XAI_API_KEY"),
    "Together": Provider("https://api.together.xyz/v1", "TOGETHER_API_KEY"),
    "Ollama (local)": Provider("http://localhost:11434/v1"),
    "LM Studio (local)": Provider("http://localhost:1234/v1"),
    "Custom": Provider("", "IRIS_API_KEY"),
}


class LLMError(RuntimeError):
    """A failure worth showing to the user as-is."""


class Cancelled(Exception):
    """The user stopped the run."""


# ──────────────────────────────────────────────────────────────
# KEYS
# ──────────────────────────────────────────────────────────────

def get_api_key(provider: str) -> str:
    """Environment/.env first, then the system keychain."""
    env = PROVIDERS[provider].key_env
    if not env:
        return ""
    value = os.getenv(env, "")
    if value and not value.lower().startswith("your_"):
        return value
    try:
        import keyring
        return keyring.get_password("IRIS", env) or ""
    except Exception as exc:
        logger.warning("System keychain unavailable: %s", exc)
        return ""


def save_api_key(provider: str, key: str):
    import keyring
    keyring.set_password("IRIS", PROVIDERS[provider].key_env, key)


# ──────────────────────────────────────────────────────────────
# MESSAGES
# ──────────────────────────────────────────────────────────────

def user_message(text: str, jpeg: Optional[bytes] = None) -> dict:
    if jpeg is None:
        return {"role": "user", "content": text}
    url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
    return {"role": "user", "content": [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": url}},
    ]}


class _Assembler:
    """Builds the assistant message from stream deltas."""

    def __init__(self):
        self.text = ""
        self.calls: List[dict] = []
        self._by_index: Dict[int, dict] = {}

    def add(self, delta: dict) -> str:
        for piece in delta.get("tool_calls") or []:
            index = piece.get("index", 0)
            call = self._by_index.get(index)
            # Some servers reuse index 0 for every call; a new id means a new call.
            if call is None or (piece.get("id") and call.get("id") and piece["id"] != call["id"]):
                call = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                self._by_index[index] = call
                self.calls.append(call)
            for key, value in piece.items():
                if key == "function":
                    call["function"]["name"] = value.get("name") or call["function"]["name"]
                    call["function"]["arguments"] += value.get("arguments") or ""
                elif key != "index" and value:
                    call[key] = value      # includes vendor extras such as thought signatures
        text = delta.get("content") or ""
        self.text += text
        return text

    def message(self) -> dict:
        message = {"role": "assistant", "content": self.text}
        if self.calls:
            for n, call in enumerate(self.calls):
                call["id"] = call["id"] or f"call_{time.time_ns()}_{n}"
                call["function"]["arguments"] = call["function"]["arguments"] or "{}"
            message["tool_calls"] = self.calls
        return message


# ──────────────────────────────────────────────────────────────
# CLIENT
# ──────────────────────────────────────────────────────────────

class LLM:
    """A connection to the provider chosen in settings. Safe to share between threads."""

    def __init__(self, provider: str, base_url: str = "", model: str = "",
                 key: Optional[str] = None, reasoning: str = "default"):
        if provider not in PROVIDERS:
            raise LLMError(f"Unknown provider '{provider}'. Pick one in Settings.")
        preset = PROVIDERS[provider]
        self.provider = provider
        self.model = model or preset.model
        self.reasoning = reasoning
        self.base_url = (base_url or preset.base_url).rstrip("/")
        if not self.base_url:
            raise LLMError("Set a base URL for the custom provider in Settings.")
        key = get_api_key(provider) if key is None else key
        if preset.key_env and not key and provider != "Custom":
            raise LLMError(f"No API key for {provider}. Add one in Settings, "
                           f"or set {preset.key_env} in .env.")
        self._http = httpx.Client(
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=httpx.Timeout(120, connect=10),
        )

    def models(self) -> List[str]:
        headers = {}
        if self.provider == "Anthropic":     # /models is the native API, not the compatible one
            headers = {"x-api-key": self._http.headers["Authorization"][7:],
                       "anthropic-version": "2023-06-01"}
        try:
            response = self._http.get(f"{self.base_url}/models", headers=headers)
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach {self.provider}: {exc}") from exc
        if response.status_code != 200:
            raise LLMError(_error_text(self.provider, response))
        return sorted(m["id"].removeprefix("models/") for m in response.json().get("data") or [])

    def complete(
        self,
        messages: List[dict],
        tools: Optional[List[dict]] = None,
        on_text: Optional[Callable[[str], None]] = None,
        cancel: Optional[threading.Event] = None,
    ) -> dict:
        """Stream one reply and return the full assistant message."""
        if not self.model:
            raise LLMError(f"Choose a model for {self.provider} in Settings.")
        cancel = cancel or threading.Event()
        events: queue.Queue = queue.Queue()
        abandoned = threading.Event()
        # Network reads happen on a helper thread so that Stop is immediate
        # even while the server is silent.
        threading.Thread(target=self._pump, args=(messages, tools, events, abandoned),
                         daemon=True).start()
        result = _Assembler()
        try:
            while True:
                if cancel.is_set():
                    raise Cancelled("stopped by user")
                try:
                    kind, value = events.get(timeout=0.05)
                except queue.Empty:
                    continue
                if kind == "delta":
                    text = result.add(value)
                    if text and on_text:
                        on_text(text)
                elif kind == "error":
                    raise value
                else:
                    break
        finally:
            abandoned.set()
        if not result.text and not result.calls:
            raise LLMError(f"{self.model} returned an empty reply.")
        return result.message()

    def _pump(self, messages, tools, events, abandoned):
        try:
            self._stream(messages, tools, events, abandoned)
            events.put(("end", None))
        except LLMError as exc:
            events.put(("error", exc))
        except httpx.HTTPError as exc:
            events.put(("error", LLMError(f"Could not reach {self.provider}: {exc}")))
        except Exception as exc:
            logger.exception("Model stream failed")
            events.put(("error", LLMError(f"Unexpected reply from {self.provider}: {exc}")))

    def _stream(self, messages, tools, events, abandoned):
        body = {"model": self.model, "messages": messages, "stream": True}
        if tools:
            body["tools"] = tools
        attempt = 0
        while not abandoned.is_set():
            if self.reasoning != "default":
                body["reasoning_effort"] = self.reasoning
            else:
                body.pop("reasoning_effort", None)
            try:
                with self._http.stream("POST", f"{self.base_url}/chat/completions", json=body) as r:
                    if r.status_code == 200:
                        for line in r.iter_lines():
                            if abandoned.is_set():
                                return
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                return
                            chunk = json.loads(data)
                            if chunk.get("error"):
                                raise LLMError(f"{self.provider}: {chunk['error']}")
                            for choice in chunk.get("choices") or []:
                                events.put(("delta", choice.get("delta") or {}))
                        return
                    r.read()
                    error = _error_text(self.provider, r)
                    status = r.status_code
            except httpx.ConnectError as exc:
                error, status = f"Could not reach {self.provider}: {exc}", 503
            if status == 400 and self.reasoning != "default" and any(
                    word in error.lower() for word in ("reasoning", "thinking", "effort")):
                logger.warning("%s rejected reasoning=%s; using its default", self.model, self.reasoning)
                self.reasoning = "default"
                continue
            attempt += 1
            if status not in (429, 500, 502, 503, 504, 529) or attempt >= 3:
                raise LLMError(error)
            abandoned.wait(0.5 * 2 ** attempt)


def _error_text(provider: str, response: httpx.Response) -> str:
    try:
        data = response.json()
        data = data[0] if isinstance(data, list) else data
        error = data.get("error", data)
        detail = error.get("message", error) if isinstance(error, dict) else error
    except Exception:
        detail = response.text
    return f"{provider} error {response.status_code}: {str(detail)[:400]}"


_cached: Optional[LLM] = None
_cached_for: tuple = ()
_lock = threading.Lock()


def get_llm() -> LLM:
    """The client for the current settings, reused until they change."""
    global _cached, _cached_for
    key = get_api_key(settings.provider) if settings.provider in PROVIDERS else ""
    wanted = (settings.provider, settings.base_url, settings.model, key, settings.reasoning)
    with _lock:
        if _cached is None or _cached_for != wanted:
            _cached = LLM(*wanted)
            _cached_for = wanted
        return _cached


def uses_pixels(model: str) -> bool:
    """Whether the model points in image pixels rather than a 0-1000 grid."""
    if settings.coordinates != "auto":
        return settings.coordinates == "pixels"
    return not any(name in model.lower() for name in ("gemini", "gemma", "qwen3"))
