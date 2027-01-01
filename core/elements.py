"""
IRIS — Clickable elements (Windows)
====================================
Reads the names and exact positions of buttons, links, fields and so on from
the accessibility tree of the window in front, so the model can click by
number instead of estimating a position from the picture.

Some apps answer slowly or not at all, so reading happens on its own thread
and callers wait only briefly. Without a result IRIS falls back to the picture.
"""

import logging
import os
import platform
import queue
import threading
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger(__name__)
MAX_ELEMENTS = 120

# UI Automation control type ids
_KINDS = {
    50000: "button", 50002: "checkbox", 50003: "dropdown", 50004: "field", 50005: "link",
    50007: "list item", 50011: "menu item", 50013: "radio", 50019: "tab", 50024: "tree item",
    50029: "row", 50031: "split button",
}
_CONTROL_TYPE, _NAME, _RECT, _ENABLED, _OFFSCREEN = 30003, 30005, 30001, 30010, 30022


@dataclass
class Element:
    kind: str
    name: str
    x: int          # centre, in desktop coordinates
    y: int


_requests: queue.Queue = queue.Queue()
_reader: Optional[threading.Thread] = None
_idle = threading.Event()
_idle.set()
_lock = threading.Lock()


def warm_up():
    """Start the reader ahead of time; its first use takes a second or more."""
    _request()


def _request() -> Optional[queue.Queue]:
    """Ask the reader thread for the current elements, unless it is still busy."""
    global _reader
    if platform.system() != "Windows":
        return None
    with _lock:
        if not _idle.is_set():
            return None           # an earlier app is still being slow; don't pile up
        if _reader is None:
            _reader = threading.Thread(target=_loop, daemon=True)
            _reader.start()
        _idle.clear()
    reply: queue.Queue = queue.Queue()
    _requests.put(reply)
    return reply


def read_elements(monitor: dict, timeout: float = 0.5) -> List[Element]:
    """Elements of the front window that lie on `monitor`, or [] if unavailable in time."""
    reply = _request()
    if reply is None:
        return []
    try:
        found = reply.get(timeout=timeout)
    except queue.Empty:
        logger.info("Element reading timed out")
        return []
    right, bottom = monitor["left"] + monitor["width"], monitor["top"] + monitor["height"]
    return [e for e in found
            if monitor["left"] <= e.x < right and monitor["top"] <= e.y < bottom][:MAX_ELEMENTS]


def _loop():
    import comtypes
    comtypes.CoInitialize()
    reader = None
    while True:
        reply = _requests.get()
        try:
            reader = reader or _Reader()
            reply.put(reader.read())
        except Exception as exc:
            logger.warning("Could not read elements: %s", exc)
            reply.put([])
        finally:
            _idle.set()


class _Reader:
    def __init__(self):
        import comtypes.client
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia
        self.uia = uia
        self.api = comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
        kinds = None
        for kind in _KINDS:
            one = self.api.CreatePropertyCondition(_CONTROL_TYPE, kind)
            kinds = one if kinds is None else self.api.CreateOrCondition(kinds, one)
        usable = self.api.CreateAndCondition(
            self.api.CreatePropertyCondition(_ENABLED, True),
            self.api.CreatePropertyCondition(_OFFSCREEN, False))
        self.wanted = self.api.CreateAndCondition(kinds, usable)
        # Fetch everything in one cross-process call instead of one per property.
        self.cache = self.api.CreateCacheRequest()
        for prop in (_CONTROL_TYPE, _NAME, _RECT):
            self.cache.AddProperty(prop)

    def read(self) -> List[Element]:
        window = front_window()
        if not window:
            return []
        root = self.api.ElementFromHandle(window)
        found = root.FindAllBuildCache(self.uia.TreeScope_Descendants, self.wanted, self.cache)
        elements = []
        for i in range(min(found.Length, MAX_ELEMENTS * 3)):
            item = found.GetElement(i)
            rect = item.CachedBoundingRectangle
            name = " ".join((item.CachedName or "").split())[:50]
            kind = _KINDS[item.CachedControlType]
            if rect.right - rect.left < 3 or rect.bottom - rect.top < 3 or not (name or kind == "field"):
                continue
            elements.append(Element(kind, name, (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2))
        return elements


def front_window() -> int:
    """The frontmost window that isn't one of IRIS's own."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    for name in ("IsWindowVisible", "IsIconic", "GetWindowTextLengthW"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    dwmapi = ctypes.WinDLL("dwmapi")
    dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    window = user32.GetForegroundWindow()
    own = False
    while window:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value == os.getpid():
            own = True
        elif not own:
            return window
        else:
            # IRIS is in front: take the next real window behind it.
            cloaked = wintypes.DWORD()
            dwmapi.DwmGetWindowAttribute(window, 14, ctypes.byref(cloaked), 4)
            if (user32.IsWindowVisible(window) and not user32.IsIconic(window)
                    and user32.GetWindowTextLengthW(window) and not cloaked.value):
                return window
        window = user32.GetWindow(window, 2)
    return 0
