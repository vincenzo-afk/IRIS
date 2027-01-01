import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ["PYNPUT_BACKEND"] = "dummy"      # never touch the real mouse or keyboard
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from PIL import Image

from config import settings
from core import automation, elements, llm, memory, vision


class FakeProvider:
    """A local OpenAI-style server. `script(body)` returns (status, deltas or error, delay)."""

    def __init__(self):
        self.requests = []
        self.script = lambda body: text("ok")
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                status, payload, delay = outer.script(body)
                time.sleep(delay)
                try:
                    self.send_response(status)
                    self.end_headers()
                    if status != 200:
                        self.wfile.write(json.dumps({"error": {"message": payload}}).encode())
                        return
                    for delta in payload:
                        line = json.dumps({"choices": [{"delta": delta}]})
                        self.wfile.write(f"data: {line}\n\n".encode())
                    self.wfile.write(b"data: [DONE]\n\n")
                except OSError:
                    pass        # client stopped listening

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()


def text(value, delay=0.0):
    return 200, [{"content": piece} for piece in value.split(" ")], delay


def calls(*items, delay=0.0):
    return 200, [{"tool_calls": [
        {"index": i, "id": f"c{i}", "type": "function",
         "function": {"name": name, "arguments": json.dumps(args)}}
        for i, (name, args) in enumerate(items)]}], delay


@pytest.fixture
def provider(monkeypatch, tmp_path):
    fake = FakeProvider()
    for name, value in dict(provider="LM Studio (local)", base_url=fake.url, model="test-model",
                            reasoning="low", coordinates="normalized", confirm="important",
                            parallel_tasks=3, max_steps=30, use_memory=False,
                            use_elements=True, yield_to_user=True).items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(llm, "_cached", None)
    monkeypatch.setattr(memory, "DB_FILE", str(tmp_path / "memory.db"))
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def desktop(monkeypatch):
    """Records input instead of performing it; the screen is a blank 2000x1000 monitor."""
    log = []
    frame = vision.Frame(Image.new("RGB", (1000, 500)), 100, 0, 2000, 1000)
    monkeypatch.setattr(automation, "get_mouse_position", lambda: (5, 5))
    monkeypatch.setattr(vision, "monitor_at", lambda x, y: {})
    monkeypatch.setattr(vision, "capture_frame", lambda *a, **k: frame)
    monkeypatch.setattr(vision, "wait_until_settled", lambda *a, **k: frame)
    monkeypatch.setattr(elements, "read_elements", lambda monitor: [
        elements.Element("button", "Save", 300, 400), elements.Element("field", "", 500, 600)])
    monkeypatch.setattr(automation.user_input, "begin", lambda on_stop: automation.user_input.reset())
    for name in ("click", "click_many", "type_text", "press_key", "hotkey", "scroll", "drag"):
        monkeypatch.setattr(automation, name,
                            lambda *a, _n=name, **k: log.append((_n, *a, *k.values())))
    return log
