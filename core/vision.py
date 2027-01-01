"""
IRIS — Screen Vision Module
============================
Fast screen capture, mapping from model coordinates back to real pixels,
screen-settle detection, and model descriptions for WATCH / TEACH.
"""

import io
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

import mss
from PIL import Image, ImageChops

from config import (
    CAPTURE_INTERVAL,
    SCREENSHOTS_DIR,
    SETTLE_TIMEOUT,
    settings,
)
from core.elements import Element

logger = logging.getLogger(__name__)
_local = threading.local()     # mss handles must stay on the thread that made them


# ──────────────────────────────────────────────────────────────
# CAPTURE
# ──────────────────────────────────────────────────────────────

@dataclass
class Frame:
    """A screenshot plus the desktop rectangle it came from."""
    image: Image.Image
    left: int
    top: int
    width: int
    height: int
    thumb: Optional[Image.Image] = None      # small copy for change detection
    elements: List[Element] = field(default_factory=list)

    def to_screen(self, x: float, y: float, pixels: bool = False) -> Tuple[int, int]:
        """
        Map a model's point to desktop coordinates. Models answer either on a
        0-1000 grid or (pixels=True) in pixels of the image they were sent.
        """
        x_range, y_range = self.image.size if pixels else (1000, 1000)
        x = min(max(float(x) / x_range, 0), 1)
        y = min(max(float(y) / y_range, 0), 1)
        return (
            self.left + min(int(x * self.width), self.width - 1),
            self.top + min(int(y * self.height), self.height - 1),
        )


def _sct():
    if not hasattr(_local, "sct"):
        _local.sct = getattr(mss, "MSS", mss.mss)()      # renamed in mss 10.2
    return _local.sct


def monitor_at(x: int, y: int) -> dict:
    """The monitor containing a desktop point (falls back to the first one)."""
    monitors = _sct().monitors[1:] or _sct().monitors
    for m in monitors:
        if m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]:
            return m
    return monitors[0]


def capture_frame(monitor: Optional[dict] = None, full_size: bool = False) -> Frame:
    """Grab one monitor (default: all of them) as a Frame."""
    monitor = monitor or _sct().monitors[0]
    img = _grab(monitor)
    return _to_frame(monitor, img, img.reduce(4), full_size)


def _grab(monitor: dict) -> Image.Image:
    raw = _sct().grab(monitor)
    return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


def _to_frame(monitor: dict, img: Image.Image, thumb: Image.Image, full_size: bool = False) -> Frame:
    if not full_size:
        img.thumbnail((settings.image_width, settings.image_width), Image.BILINEAR, reducing_gap=2.0)
    return Frame(img, monitor["left"], monitor["top"], monitor["width"], monitor["height"], thumb)


def capture_screenshot() -> Image.Image:
    return capture_frame().image


def encode_jpeg(img: Image.Image) -> bytes:
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=settings.image_quality)
    return buffer.getvalue()


def save_screenshot(img: Image.Image, filename: str = "latest.jpg") -> str:
    path = os.path.join(SCREENSHOTS_DIR, filename)
    img.save(path, format="JPEG", quality=settings.image_quality)
    return path


# ──────────────────────────────────────────────────────────────
# CHANGE DETECTION
# ──────────────────────────────────────────────────────────────

def screens_differ(a: Image.Image, b: Image.Image, tolerance: int = 24) -> bool:
    """True if the images differ by more than noise (a blinking caret is noise)."""
    if a.size != b.size:
        return True
    diff = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > tolerance else 0)
    changed = diff.histogram()[255]
    return changed > a.width * a.height * 0.0005


def wait_until_settled(
    monitor: Optional[dict] = None,
    before: Optional[Frame] = None,
    timeout: float = SETTLE_TIMEOUT,
    cancelled: Callable[[], bool] = lambda: False,
) -> Frame:
    """
    Return a frame as soon as two consecutive captures match, instead of
    sleeping a fixed time. With `before`, first wait for the screen to change
    from it (used after launching an app). Never waits longer than `timeout`.
    """
    monitor = monitor or _sct().monitors[0]
    deadline = time.monotonic() + timeout
    time.sleep(0.05)
    img = _grab(monitor)
    thumb = img.reduce(4)
    while time.monotonic() < deadline and not cancelled():
        time.sleep(0.03)       # the grab itself adds tens of milliseconds
        previous, img = thumb, _grab(monitor)
        thumb = img.reduce(4)
        if not screens_differ(previous, thumb) and (
                before is None or screens_differ(before.thumb, thumb)):
            break
    return _to_frame(monitor, img, thumb)


# ──────────────────────────────────────────────────────────────
# DESCRIPTIONS
# ──────────────────────────────────────────────────────────────

def ask_about_image(prompt: str, img: Image.Image) -> str:
    from core.llm import get_llm, user_message

    message = get_llm().complete([user_message(prompt, encode_jpeg(img))])
    return message["content"].strip()


def analyze_screen(img: Optional[Image.Image] = None, context: str = "") -> str:
    """Describe a screenshot (captures a fresh one if none is given)."""
    prompt = (
        "Describe the current screen in at most four sentences: active window, "
        "key visible text, and any errors or alerts."
    )
    if context:
        prompt += f"\n\nUser goal context: {context}"
    return ask_about_image(prompt, img or capture_screenshot())


def read_text_on_screen(img: Optional[Image.Image] = None) -> str:
    return ask_about_image(
        "Extract ALL visible text from this screenshot verbatim. "
        "Return only the text content, preserving layout where possible.",
        img or capture_screenshot(),
    )


def find_element(description: str, img: Optional[Image.Image] = None) -> str:
    return ask_about_image(
        f"Locate this UI element on the screen: '{description}'. "
        "Describe its position. If not found, say 'NOT FOUND'.",
        img or capture_screenshot(),
    )


# ──────────────────────────────────────────────────────────────
# BACKGROUND WATCHER (WATCH MODE)
# ──────────────────────────────────────────────────────────────

class ScreenWatcher:
    """Describes the screen in the background, only when it has changed."""

    def __init__(
        self,
        interval: float = CAPTURE_INTERVAL,
        on_update: Optional[Callable[[str, Image.Image], None]] = None,
    ):
        self.interval = interval
        self.on_update = on_update
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.latest_description: str = ""
        self.latest_image: Optional[Image.Image] = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self):
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as exc:
                logger.error("ScreenWatcher error: %s", exc)
            self._stop.wait(self.interval)

    def _tick(self):
        img = capture_screenshot()
        if self.latest_image is not None and not screens_differ(self.latest_image, img):
            return
        self.latest_description = analyze_screen(img)
        self.latest_image = img
        if self.on_update:
            self.on_update(self.latest_description, img)
