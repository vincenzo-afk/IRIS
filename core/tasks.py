"""
IRIS — Task Manager
====================
Runs several requests at once. Questions, searches and page reads overlap
freely; tasks that need the mouse and keyboard take turns (see core.agent).
"""

import itertools
import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from config import settings
from core.agent import IRISAgent
from core.llm import Cancelled, LLMError

logger = logging.getLogger(__name__)


@dataclass
class Task:
    id: int
    goal: str
    agent: IRISAgent
    status: str = "queued"          # queued / running / done / stopped / failed
    steps: int = 0
    started: float = 0.0
    finished: float = 0.0
    result: str = ""

    @property
    def active(self) -> bool:
        return self.status in ("queued", "running")

    @property
    def elapsed(self) -> float:
        return (self.finished or time.monotonic()) - self.started if self.started else 0.0


class TaskManager:
    """
    on_event(kind, task, data) is called from worker threads. Kinds:
    queued, started, text (data=str), step (data=(action, result)), finished.
    on_confirm(task, action) -> bool may block its worker until the user answers.
    """

    def __init__(self, on_event: Callable, on_confirm: Callable[[Task, str], bool],
                 on_desktop: Optional[Callable[[bool], Optional[bool]]] = None,
                 on_highlight: Optional[Callable] = None):
        self.on_event = on_event
        self.on_confirm = on_confirm
        self.on_desktop = on_desktop
        self.on_highlight = on_highlight
        self.tasks: Dict[int, Task] = {}
        self.history: List[dict] = []
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def submit(self, goal: str, control: bool = True) -> Task:
        with self._lock:
            # Tasks running side by side each get their own copy of the conversation.
            task = Task(next(self._ids), goal, IRISAgent(
                control, on_desktop=self.on_desktop, on_highlight=self.on_highlight,
                history=list(self.history)))
            task.agent.on_confirm = lambda action: self.on_confirm(task, action)
            self.tasks[task.id] = task
        self.on_event("queued", task, None)
        self._start_waiting()
        return task

    def cancel(self, task_id: Optional[int] = None):
        """Stop one task, or all of them."""
        ended = []
        with self._lock:
            for task in self.tasks.values():
                if task.active and task_id in (None, task.id):
                    task.agent.cancel()
                    if task.status == "queued":
                        task.status, task.result = "stopped", "Stopped before it started."
                        ended.append(task)
        for task in ended:
            self.on_event("finished", task, None)

    def clear_history(self):
        with self._lock:
            self.history.clear()

    def _start_waiting(self):
        with self._lock:
            running = sum(t.status == "running" for t in self.tasks.values())
            waiting = [t for t in self.tasks.values() if t.status == "queued"]
            starting = waiting[:max(settings.parallel_tasks - running, 0)]
            for task in starting:
                task.status, task.started = "running", time.monotonic()
        for task in starting:
            threading.Thread(target=self._work, args=(task,), daemon=True).start()

    def _work(self, task: Task):
        def on_step(step, action, result):
            task.steps = step
            self.on_event("step", task, (action, result))

        self.on_event("started", task, None)
        try:
            task.result = task.agent.run(
                task.goal, on_step, lambda text: self.on_event("text", task, text))
            status = "done"
        except Cancelled as exc:
            task.result, status = f"Stopped: {exc}.", "stopped"
        except LLMError as exc:
            task.result, status = str(exc), "failed"
        except Exception as exc:
            logger.exception("Task %d failed", task.id)
            task.result, status = f"Something went wrong: {exc}", "failed"
        with self._lock:
            task.finished, task.status = time.monotonic(), status
            if status == "done":
                self.history += task.agent.history[-2:]
                del self.history[:-16]
        self.on_event("finished", task, None)
        self._start_waiting()
