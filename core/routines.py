"""
IRIS — Routines
================
Requests saved under a name, run with one click or daily at a set time while
the app is open.
"""

import json
import logging
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import List

from config import DATA_DIR

logger = logging.getLogger(__name__)
ROUTINES_FILE = os.path.join(DATA_DIR, "routines.json")


@dataclass
class Routine:
    name: str
    goal: str
    time: str = ""              # "HH:MM", or blank to run only by hand
    weekdays_only: bool = False
    last_run: str = ""          # date of the last scheduled run
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])


def valid_time(value: str) -> bool:
    return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value))


def load() -> List[Routine]:
    try:
        with open(ROUTINES_FILE, encoding="utf-8") as f:
            return [Routine(**item) for item in json.load(f)]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError) as exc:
        logger.error("Could not read routines: %s", exc)
        return []


def save(routines: List[Routine]):
    tmp = ROUTINES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in routines], f, indent=2)
    os.replace(tmp, ROUTINES_FILE)


def due(routines: List[Routine], now: datetime, grace_minutes: int = 5) -> List[Routine]:
    """
    Routines whose time has just come. One missed by more than the grace period
    (computer asleep, app closed) is skipped, so nothing fires by surprise later.
    """
    ready = []
    for r in routines:
        if not valid_time(r.time) or r.last_run == now.date().isoformat():
            continue
        if r.weekdays_only and now.weekday() >= 5:
            continue
        hour, minute = map(int, r.time.split(":"))
        late = (now.hour - hour) * 60 + now.minute - minute
        if 0 <= late <= grace_minutes:
            ready.append(r)
    return ready
