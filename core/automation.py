"""
IRIS — Computer Automation
===========================
Mouse, keyboard and clipboard, in real desktop coordinates on any monitor.
"""

import logging
import platform
import time
from typing import List, Optional, Tuple

if platform.system() == "Windows":
    # Must happen before any window or capture, or scaled displays misplace clicks.
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass       # already set

from pynput import mouse as pynput_mouse
from pynput.keyboard import Controller as KeyboardController, Key, KeyCode
from pynput.mouse import Button, Controller as MouseController

from config import ACTION_PAUSE

logger = logging.getLogger(__name__)
_mouse = MouseController()
_kb = KeyboardController()
_placed: Optional[Tuple[int, int]] = None      # where IRIS last put the cursor


class FailSafeException(Exception):
    """The user pushed the mouse into the top-left corner to stop IRIS."""


def check_failsafe():
    position = get_mouse_position()
    if position == (0, 0) and _placed != (0, 0):
        raise FailSafeException()


# ──────────────────────────────────────────────────────────────
# MOUSE
# ──────────────────────────────────────────────────────────────

def get_mouse_position() -> Tuple[int, int]:
    x, y = _mouse.position
    return int(x), int(y)


def move_mouse(x: int, y: int):
    global _placed
    check_failsafe()
    _mouse.position = (x, y)
    _placed = (x, y)
    time.sleep(ACTION_PAUSE)


def click(x: int, y: int, button: str = "left", count: int = 1):
    move_mouse(x, y)
    _mouse.click(Button[button], count)
    time.sleep(ACTION_PAUSE)


def double_click(x: int, y: int):
    click(x, y, count=2)


def right_click(x: int, y: int):
    click(x, y, button="right")


def click_many(points: List[Tuple[int, int]], button: str = "left", hold: str = ""):
    """Click several points in order, optionally holding a modifier (multi-select)."""
    held = [parse_key(k) for k in hold.split("+") if k.strip()]
    with _kb.pressed(*held):
        for x, y in points:
            click(x, y, button)


def drag(x1: int, y1: int, x2: int, y2: int, steps: int = 12):
    """Press at the start, move through intermediate points, release at the end."""
    move_mouse(x1, y1)
    _mouse.press(Button.left)
    try:
        for i in range(1, steps + 1):
            move_mouse(x1 + (x2 - x1) * i // steps, y1 + (y2 - y1) * i // steps)
    finally:
        _mouse.release(Button.left)


def scroll(x: int, y: int, clicks: int = 5, direction: str = "down"):
    dx, dy = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}[direction]
    move_mouse(x, y)
    _mouse.scroll(dx * clicks, dy * clicks)


# ──────────────────────────────────────────────────────────────
# KEYBOARD
# ──────────────────────────────────────────────────────────────

_ALIASES = {
    "control": "ctrl", "return": "enter", "escape": "esc", "del": "delete", "option": "alt",
    "win": "cmd", "windows": "cmd", "super": "cmd", "meta": "cmd", "command": "cmd",
    "pageup": "page_up", "pagedown": "page_down", "pgup": "page_up", "pgdn": "page_down",
    "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
    "printscreen": "print_screen", "capslock": "caps_lock", "plus": "+",
}


def parse_key(name: str):
    name = name.strip()
    lowered = name.lower().replace(" ", "")
    lowered = _ALIASES.get(lowered, lowered)
    if lowered in Key.__members__:
        return Key[lowered]
    if len(lowered) == 1:
        return KeyCode.from_char(lowered)
    raise ValueError(f"unknown key '{name}'")


def type_text(text: str):
    """Type any Unicode text, a few characters at a time so Stop stays responsive."""
    for start in range(0, len(text), 40):
        check_failsafe()
        _kb.type(text[start:start + 40])
    time.sleep(ACTION_PAUSE)


def hotkey(*keys: str):
    """Press keys together, e.g. hotkey('ctrl', 'c')."""
    check_failsafe()
    parsed = [parse_key(k) for k in keys]
    with _kb.pressed(*parsed[:-1]):
        _kb.tap(parsed[-1])
    time.sleep(ACTION_PAUSE)


def press_key(key: str, times: int = 1):
    for _ in range(times):
        hotkey(key)


# ──────────────────────────────────────────────────────────────
# CLIPBOARD
# ──────────────────────────────────────────────────────────────

def get_clipboard() -> str:
    import pyperclip
    return pyperclip.paste()


def set_clipboard(text: str):
    import pyperclip
    pyperclip.copy(text)


# ──────────────────────────────────────────────────────────────
# CURSOR TRACKING
# ──────────────────────────────────────────────────────────────

class CursorTracker:
    """Tracks the real mouse position in the background."""

    def __init__(self):
        self.position: Tuple[int, int] = get_mouse_position()
        self._listener: Optional[pynput_mouse.Listener] = None

    def start(self):
        self._listener = pynput_mouse.Listener(on_move=self._on_move)
        self._listener.start()

    def stop(self):
        if self._listener:
            self._listener.stop()

    def _on_move(self, x, y, *_):
        self.position = (int(x), int(y))
