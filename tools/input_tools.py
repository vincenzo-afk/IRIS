"""
IRIS — Input Tools
===================
Named wrappers around core.automation for use by the agent.
"""

from core.automation import (
    click,
    click_many,
    double_click,
    right_click,
    drag,
    scroll,
    type_text,
    press_key,
    hotkey,
    get_clipboard,
    set_clipboard,
    move_mouse,
    get_mouse_position,
)

__all__ = [
    "click",
    "click_many",
    "double_click",
    "right_click",
    "drag",
    "scroll",
    "type_text",
    "press_key",
    "hotkey",
    "get_clipboard",
    "set_clipboard",
    "move_mouse",
    "get_mouse_position",
]
