"""
IRIS Configuration
==================
Fixed paths and constants, plus `settings`: everything the user can change,
edited in the app and saved to data/settings.json. API keys are never written
there; they come from the environment/.env or the system keychain.
"""

import json
import logging
import os
from dataclasses import asdict, dataclass, fields

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

LOGS_DIR = os.path.join(BASE_DIR, "logs")
SCREENSHOTS_DIR = os.path.join(BASE_DIR, "screenshots")
DATA_DIR = os.path.join(BASE_DIR, "data")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
for _path in (LOGS_DIR, SCREENSHOTS_DIR, DATA_DIR):
    os.makedirs(_path, exist_ok=True)

# ──────────────────────────────────────────────
# KEYS AND IDENTITY
# ──────────────────────────────────────────────
MEM0_API_KEY: str = os.getenv("MEM0_API_KEY", "")          # blank = built-in local memory
ELEVENLABS_API_KEY: str = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID: str = "21m00Tcm4TlvDq8ikWAM"
USER_ID: str = os.getenv("IRIS_USER_ID", "iris_user_01")

# ──────────────────────────────────────────────
# TIMING
# ──────────────────────────────────────────────
CAPTURE_INTERVAL: float = 2.0          # WATCH mode: seconds between checks
ACTION_PAUSE: float = 0.03             # Seconds between low-level input events
SETTLE_TIMEOUT: float = 1.2            # Max wait for the screen to stop changing
APP_OPEN_TIMEOUT: float = 4.0          # Max wait for a launched app/page to appear

# ──────────────────────────────────────────────
# VOICE AND MEMORY
# ──────────────────────────────────────────────
STT_MODEL: str = "base"                # Whisper: tiny / base / small / medium / large
TTS_RATE: int = 170
WAKE_WORD: str = "hey iris"
MEMORY_TOP_K: int = 5

# ──────────────────────────────────────────────
# CURSOR OVERLAY (TEACH / VOICE)
# ──────────────────────────────────────────────
OVERLAY_WIDTH: int = 360
OVERLAY_HEIGHT: int = 80
OVERLAY_OFFSET_X: int = 20
OVERLAY_OFFSET_Y: int = 20
OVERLAY_BG: str = "#0d0d0d"
OVERLAY_FG: str = "#00ff88"
OVERLAY_FONT: tuple = ("Segoe UI", 11)
OVERLAY_ALPHA: float = 0.92


# ──────────────────────────────────────────────
# USER SETTINGS
# ──────────────────────────────────────────────
@dataclass
class Settings:
    provider: str = os.getenv("IRIS_PROVIDER", "Gemini")
    base_url: str = os.getenv("IRIS_BASE_URL", "")     # blank = the provider's default
    model: str = os.getenv("IRIS_MODEL", "")           # blank = the provider's default
    reasoning: str = "low"          # default / none / minimal / low / medium / high
    coordinates: str = "auto"       # auto / normalized / pixels
    user_name: str = os.getenv("IRIS_USER_NAME", "User")
    instructions: str = ""          # extra system-prompt text
    confirm: str = "important"      # important / every action
    max_steps: int = 30
    parallel_tasks: int = 3
    image_width: int = 1440         # screenshots are shrunk to this before upload
    image_quality: int = 75
    use_memory: bool = True
    use_elements: bool = True       # read button names and positions (Windows)
    yield_to_user: bool = True      # pause while the user touches mouse or keyboard
    speak_replies: bool = False
    tts_engine: str = "pyttsx3"     # pyttsx3 / elevenlabs / gtts
    theme: str = "dark"             # dark / light / system
    always_on_top: bool = False
    hotkey_open: str = "<ctrl>+<alt>+<space>"
    hotkey_stop: str = "<ctrl>+<alt>+x"

    def save(self):
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)
        os.replace(tmp, SETTINGS_FILE)

    @classmethod
    def load(cls) -> "Settings":
        result = cls()
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                stored = json.load(f)
        except FileNotFoundError:
            return result
        except (OSError, ValueError) as exc:
            logging.getLogger(__name__).error("Ignoring unreadable settings: %s", exc)
            return result
        for field in fields(cls):
            value = stored.get(field.name)
            if type(value) is type(getattr(result, field.name)):
                setattr(result, field.name, value)
        return result


settings = Settings.load()
