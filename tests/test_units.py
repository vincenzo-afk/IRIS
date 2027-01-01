import json

import numpy as np
import pytest
from PIL import Image

import config
from core import automation, memory
from core.vision import Frame, screens_differ


def test_frame_maps_to_offset_monitor():
    frame = Frame(Image.new("RGB", (1000, 500)), -1920, 100, 1920, 1080)
    assert frame.to_screen(0, 0) == (-1920, 100)
    assert frame.to_screen(1000, 1000) == (-1, 1179)
    assert frame.to_screen(5000, -5) == (-1, 100)


def test_caret_is_noise_but_a_dialog_is_not():
    base = Image.new("RGB", (1000, 600), "white")
    caret, dialog = base.copy(), base.copy()
    caret.paste("black", (10, 10, 12, 30))
    dialog.paste("gray", (300, 200, 600, 400))
    assert not screens_differ(base, caret)
    assert screens_differ(base, dialog)


def test_memory_round_trip(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "DB_FILE", str(tmp_path / "m.db"))
    monkeypatch.setattr(memory, "MEM0_API_KEY", "")
    assert memory.add_memory("The user's favourite editor is Zed")
    assert memory.search_memory('which "editor" do I like?') == ["The user's favourite editor is Zed"]
    assert memory.search_memory("?!") == []


def test_settings_ignore_bad_values(monkeypatch, tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"max_steps": "lots", "theme": "light", "unknown": 1}))
    monkeypatch.setattr(config, "SETTINGS_FILE", str(path))
    loaded = config.Settings.load()
    assert (loaded.max_steps, loaded.theme) == (30, "light")


def test_unknown_key_is_an_error():
    with pytest.raises(ValueError):
        automation.parse_key("notakey")


def test_wake_word(monkeypatch):
    pytest.importorskip("sounddevice")
    from core.voice import extract_command, transcribe_audio
    assert extract_command("Hey, Iris! Open Notepad.") == "Open Notepad."
    assert extract_command("hey iris") == ""
    assert extract_command("hello") is None
    assert transcribe_audio(np.zeros(0)) == ""


def test_routines_due(monkeypatch, tmp_path):
    from datetime import datetime
    from core import routines
    monkeypatch.setattr(routines, "ROUTINES_FILE", str(tmp_path / "r.json"))
    daily = routines.Routine("a", "check mail", "09:00")
    work = routines.Routine("b", "standup", "09:00", weekdays_only=True)
    routines.save([daily, work, routines.Routine("c", "by hand")])
    items = routines.load()
    saturday = datetime(2027, 1, 2, 9, 2)
    assert [r.name for r in routines.due(items, saturday)] == ["a"]
    assert [r.name for r in routines.due(items, datetime(2027, 1, 4, 9, 0))] == ["a", "b"]
    assert routines.due(items, datetime(2027, 1, 4, 11, 0)) == []      # missed: skipped
    items[0].last_run = "2027-01-02"
    assert routines.due(items, saturday) == []
    assert not routines.valid_time("9:00") and not routines.valid_time("24:00")


def test_escape_twice_stops(monkeypatch):
    stops = []
    watcher = automation.UserInput()
    watcher._on_stop = lambda: stops.append(1)
    escape = automation.Key.esc
    watcher._pressed(escape, True)
    watcher._pressed(escape, True)
    assert not stops and not watcher.active_within(1)      # IRIS's own key presses
    watcher._pressed(escape, False)
    watcher._pressed(escape, False)
    assert stops and watcher.active_within(1)
