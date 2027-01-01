"""
IRIS — System Tools
====================
Open apps, send notifications, manage the system.
Cross-platform (macOS / Windows / Linux).
"""

import logging
import os
import platform
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)
_SYSTEM = platform.system()


def open_url(url: str) -> str:
    """Open a web address in the default browser."""
    import webbrowser
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("only http(s) URLs can be opened")
    webbrowser.open(url)
    return f"Opened {url}"


_WINDOWS_APPS = {
    "calculator": "calc", "file explorer": "explorer", "explorer": "explorer",
    "terminal": "wt", "command prompt": "cmd", "task manager": "taskmgr",
    "paint": "mspaint", "settings": "ms-settings:", "edge": "msedge",
    "microsoft edge": "msedge", "google chrome": "chrome", "word": "winword",
    "powerpoint": "powerpnt", "vs code": "code", "visual studio code": "code",
}


def _start_windows(app_name: str):
    """Try the name directly, then the closest Start menu shortcut."""
    target = _WINDOWS_APPS.get(app_name.strip().lower(), app_name)
    try:
        os.startfile(target)
        return
    except OSError:
        pass
    matches = []
    for root in (os.environ.get("APPDATA", ""), os.environ.get("PROGRAMDATA", "")):
        menu = Path(root, "Microsoft", "Windows", "Start Menu", "Programs")
        matches += [p for p in menu.rglob("*.lnk") if app_name.strip().lower() in p.stem.lower()]
    if not matches:
        raise FileNotFoundError(f"no installed app matches '{app_name}'")
    os.startfile(min(matches, key=lambda p: len(p.stem)))


def open_app(app_name: str) -> str:
    """
    Open an application by name.
    Handles macOS (open -a), Windows (start), and Linux (subprocess).
    """
    logger.info("Opening app: %s", app_name)
    try:
        if _SYSTEM == "Darwin":
            # Try 'open -a AppName' first
            result = subprocess.run(
                ["open", "-a", app_name],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode != 0:
                # Fall back to Spotlight-style open
                subprocess.Popen(["open", app_name])
        elif _SYSTEM == "Windows":
            _start_windows(app_name)
        else:
            subprocess.Popen([app_name])

        return f"Opened '{app_name}' successfully"
    except Exception as exc:
        logger.error("open_app failed: %s", exc)
        return f"Error: could not open '{app_name}': {exc}"


def get_clipboard() -> str:
    from core.automation import get_clipboard as _gc
    return _gc()


def set_clipboard(text: str):
    from core.automation import set_clipboard as _sc
    _sc(text)


def notify(title: str, message: str):
    """Send a desktop notification."""
    try:
        if _SYSTEM == "Darwin":
            script = (
                f'display notification "{message}" with title "{title}"'
            )
            subprocess.run(["osascript", "-e", script])
        elif _SYSTEM == "Windows":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, title, 0)
        else:
            subprocess.run(["notify-send", title, message])
        logger.info("Notification: [%s] %s", title, message)
    except Exception as exc:
        logger.error("notify failed: %s", exc)


def run_shell(command: str, timeout: int = 30) -> str:
    """
    Run a shell command and return combined stdout+stderr.
    CAUTION: Only call this when the user explicitly requests shell execution.
    """
    logger.warning("Shell command: %s", command)
    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = result.stdout + result.stderr
        return output.strip() or "(no output)"
    except subprocess.TimeoutExpired:
        return "Command timed out"
    except Exception as exc:
        return f"Shell error: {exc}"


def get_active_window_title() -> str:
    """Return the title of the currently focused window."""
    try:
        if _SYSTEM == "Darwin":
            script = 'tell application "System Events" to get name of first application process whose frontmost is true'
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, timeout=3
            )
            return result.stdout.strip()
        elif _SYSTEM == "Windows":
            import ctypes
            buf = ctypes.create_unicode_buffer(512)
            ctypes.windll.user32.GetWindowTextW(
                ctypes.windll.user32.GetForegroundWindow(), buf, 512
            )
            return buf.value
        else:
            result = subprocess.run(
                ["xdotool", "getactivewindow", "getwindowname"],
                capture_output=True, text=True, timeout=3
            )
            return result.stdout.strip()
    except Exception as exc:
        return f"Unknown ({exc})"
