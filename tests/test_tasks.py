import threading
import time

from config import settings
from conftest import calls, text
from core import automation
from core.tasks import TaskManager


class Harness:
    def __init__(self, count):
        self.left, self.done = count, threading.Event()
        self.events = []
        self.desktop = []
        self.manager = TaskManager(self.event, lambda task, action: True, self.desktop.append)

    def event(self, kind, task, data):
        self.events.append((kind, task.id, data))
        if kind == "finished":
            self.left -= 1
            if not self.left:
                self.done.set()


def test_questions_run_side_by_side(provider, desktop):
    together = threading.Barrier(3, timeout=10)      # only passes if all three overlap

    def script(body):
        together.wait()
        return text("ok")

    provider.script = script
    h = Harness(3)
    for i in range(3):
        h.manager.submit(f"question {i}")
    assert h.done.wait(15)
    assert {t.status for t in h.manager.tasks.values()} == {"done"}


def test_desktop_tasks_never_overlap(provider, desktop, monkeypatch):
    active, overlaps = [], []

    def click(*_a, **_k):
        active.append(1)
        overlaps.append(len(active) > 1)
        time.sleep(0.1)
        active.pop()

    monkeypatch.setattr(automation, "click", click)

    def script(body):
        acted = sum("Screen after" in str(m) for m in body["messages"])
        return text("done") if acted >= 2 else calls(("click", {"x": 1, "y": 1}))

    provider.script = script
    h = Harness(2)
    h.manager.submit("a")
    h.manager.submit("b")
    assert h.done.wait(15)
    assert overlaps == [False] * 4
    # each task's hold on the desktop is released before the next one starts
    assert h.desktop == [True, False, True, False]


def test_queue_limit_and_stop_all(provider, desktop, monkeypatch):
    monkeypatch.setattr(settings, "parallel_tasks", 1)
    provider.script = lambda body: text("late", delay=3)
    h = Harness(3)
    for i in range(3):
        h.manager.submit(str(i))
    time.sleep(0.2)
    assert [t.status for t in h.manager.tasks.values()] == ["running", "queued", "queued"]
    h.manager.cancel()
    assert h.done.wait(2)
    assert {t.status for t in h.manager.tasks.values()} == {"stopped"}
