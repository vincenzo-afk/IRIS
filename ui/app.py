"""
IRIS — Desktop App
===================
Main window (conversation, live task list, settings), a hotkey quick bar, and
a small status strip shown while IRIS is using the mouse and keyboard.

Tk widgets are touched only on the main thread. Worker threads and hotkeys
post callables to a queue that the main thread drains.
"""

import logging
import platform
import queue
import threading
import tkinter as tk
from datetime import datetime
from typing import Dict, Optional

import core.automation  # noqa: F401  (sets DPI awareness before any window exists)
import customtkinter as ctk

from config import settings
from core.llm import Cancelled, PROVIDERS, get_api_key
from core import elements, routines
from core.tasks import Task, TaskManager
from ui.routines_page import RoutinesPage
from ui.settings_page import SettingsPage

logger = logging.getLogger(__name__)

FONT = "Segoe UI" if platform.system() == "Windows" else "Helvetica"
ACCENT = ("#0f766e", "#2dd4bf")
ACCENT_HOVER = ("#115e59", "#14b8a6")
ON_ACCENT = ("#ffffff", "#06211e")
SURFACE = ("#f4f6f6", "#15191b")
PANEL = ("#ffffff", "#1d2325")
TEXT = ("#16201f", "#e6edec")
MUTED = ("#5b6b69", "#8fa3a0")
DANGER = ("#b42318", "#f97066")
STATUS = {
    "queued": ("Queued", MUTED), "running": ("Working", ACCENT), "done": ("Done", MUTED),
    "stopped": ("Stopped", MUTED), "failed": ("Failed", DANGER),
}


def pretty_hotkey(spec: str) -> str:
    return "+".join(p.strip("<>").capitalize() for p in spec.split("+"))


def hide_from_capture(window, hidden: bool = True):
    """Keep a window out of screenshots (Windows 10 2004+; a no-op elsewhere)."""
    if platform.system() != "Windows":
        return
    import ctypes
    window.update_idletasks()
    user32 = ctypes.windll.user32
    user32.GetAncestor.restype = ctypes.c_void_p
    hwnd = user32.GetAncestor(ctypes.c_void_p(window.winfo_id()), 2)
    user32.SetWindowDisplayAffinity(ctypes.c_void_p(hwnd), 0x11 if hidden else 0)


class TaskRow(ctk.CTkFrame):
    def __init__(self, parent, task: Task, on_stop, on_steer):
        super().__init__(parent, fg_color="transparent")
        self.task = task
        self.grid_columnconfigure(0, weight=1)
        goal = task.goal if len(task.goal) <= 60 else task.goal[:59] + "…"
        ctk.CTkLabel(self, text=goal, font=(FONT, 13), text_color=TEXT, anchor="w",
                     justify="left", wraplength=120).grid(row=0, column=0, sticky="ew")
        self.status = ctk.CTkLabel(self, text="", font=(FONT, 12), anchor="w", height=18)
        self.status.grid(row=1, column=0, sticky="ew")
        self.stop = ctk.CTkButton(self, text="Stop", width=48, height=26, font=(FONT, 12),
                                  fg_color="transparent", border_width=1, text_color=TEXT,
                                  border_color=MUTED, hover_color=SURFACE,
                                  command=lambda: on_stop(task.id))
        self.stop.grid(row=0, column=2, rowspan=2, padx=(4, 0))
        self.steer = ctk.CTkButton(self, text="Adjust", width=54, height=26, font=(FONT, 12),
                                   fg_color="transparent", text_color=MUTED, hover_color=SURFACE,
                                   command=lambda: on_steer(task))
        self.steer.grid(row=0, column=1, rowspan=2, padx=(4, 0))
        self.refresh()

    def refresh(self):
        label, color = STATUS[self.task.status]
        if self.task.started:
            label += f"  ·  {self.task.elapsed:.0f}s"
        if self.task.steps:
            label += f"  ·  {self.task.steps} step{'s' if self.task.steps != 1 else ''}"
        self.status.configure(text=label, text_color=color)
        if not self.task.active:
            self.stop.grid_remove()
            self.steer.grid_remove()


class App(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode(settings.theme)
        super().__init__(fg_color=SURFACE)
        self.title("IRIS")
        self.geometry("980x680")
        self.minsize(760, 520)
        self._calls: queue.Queue = queue.Queue()
        self._rows: Dict[int, TaskRow] = {}
        self._marks: Dict[int, str] = {}        # where each task's output goes in the log
        self._hotkeys = None
        self._was_minimized = False
        self._prompts: Dict[int, tuple] = {}
        self._closing = False
        self._steering: Optional[Task] = None
        self._routines = routines.load()
        self.manager = TaskManager(self._on_event, self._on_confirm, self._on_desktop,
                                   lambda *box: self.post(lambda: self._highlight(*box)))

        self._build()
        self._build_strip()
        self._build_quick_bar()
        self.apply_settings()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(30, self._drain)
        self.after(1000, self._tick)
        elements.warm_up()
        self.entry.focus_set()
        if PROVIDERS[settings.provider].key_env and not get_api_key(settings.provider):
            self.show("Settings")
            self.settings_page.result.configure(
                text="Welcome. Choose a provider, paste its API key, then Save settings.")

    # ── Layout ──────────────────────────────────────────────────

    def _build(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        side = ctk.CTkFrame(self, width=270, corner_radius=0, fg_color=PANEL)
        side.grid(row=0, column=0, sticky="nsw")
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(3, weight=1)
        ctk.CTkLabel(side, text="IRIS", font=(FONT, 22, "bold"), text_color=TEXT,
                     anchor="w").grid(row=0, column=0, padx=18, pady=(18, 0), sticky="ew")
        self.model_label = ctk.CTkLabel(side, text="", font=(FONT, 12), text_color=MUTED,
                                        anchor="w", justify="left", wraplength=230)
        self.model_label.grid(row=1, column=0, padx=18, pady=(0, 12), sticky="ew")
        self.tabs = ctk.CTkSegmentedButton(
            side, values=["Chat", "Routines", "Settings"], command=self.show, font=(FONT, 13),
            selected_color="#0f766e", selected_hover_color="#115e59",
            unselected_color="#4a5654", unselected_hover_color="#5b6b69",
            fg_color="#4a5654", text_color="#ffffff")
        self.tabs.set("Chat")
        self.tabs.grid(row=2, column=0, padx=18, pady=(0, 12), sticky="ew")
        self.task_list = ctk.CTkScrollableFrame(side, fg_color="transparent", label_text="Tasks",
                                                label_font=(FONT, 13, "bold"), label_text_color=TEXT,
                                                label_fg_color="transparent", label_anchor="w")
        self.task_list.grid(row=3, column=0, padx=8, sticky="nsew")
        self.task_list.grid_columnconfigure(0, weight=1)
        self.no_tasks = ctk.CTkLabel(self.task_list, text="Nothing running.\nYou can send several at once.",
                                     font=(FONT, 12), text_color=MUTED, justify="left", anchor="w")
        self.no_tasks.grid(sticky="ew", padx=4)
        self.stop_all = ctk.CTkButton(side, text="Stop everything", height=34, font=(FONT, 13),
                                      fg_color="transparent", border_width=1, text_color=DANGER,
                                      border_color=DANGER, hover_color=SURFACE,
                                      command=self.manager.cancel)
        self.stop_all.grid(row=4, column=0, padx=18, pady=(8, 4), sticky="ew")
        self.hint = ctk.CTkLabel(side, text="", font=(FONT, 11), text_color=MUTED,
                                 justify="left", anchor="w", wraplength=230)
        self.hint.grid(row=5, column=0, padx=18, pady=(0, 14), sticky="ew")

        self.chat = ctk.CTkFrame(self, fg_color="transparent")
        self.chat.grid_columnconfigure(0, weight=1)
        self.chat.grid_rowconfigure(0, weight=1)
        self.log = ctk.CTkTextbox(self.chat, font=(FONT, 14), wrap="word", fg_color=PANEL,
                                  text_color=TEXT, corner_radius=10, spacing3=3)
        self.log.grid(row=0, column=0, columnspan=4, sticky="nsew", padx=16, pady=(16, 10))
        self.log.tag_config("step", lmargin1=16, lmargin2=28)
        self._welcome()
        self.entry = ctk.CTkEntry(self.chat, height=44, font=(FONT, 14),
                                  placeholder_text="Ask something, or tell IRIS what to do")
        self.entry.grid(row=1, column=0, sticky="ew", padx=(16, 8), pady=(0, 10))
        self.entry.bind("<Return>", lambda _e: self._send_from(self.entry))
        ctk.CTkButton(self.chat, text="Send", width=76, height=44, font=(FONT, 14, "bold"),
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                      command=lambda: self._send_from(self.entry)).grid(row=1, column=1, pady=(0, 10))
        self.talk = ctk.CTkButton(self.chat, text="Talk", width=76, height=44, font=(FONT, 14),
                                  fg_color="transparent", border_width=1, border_color=MUTED,
                                  text_color=TEXT, hover_color=PANEL, command=self._talk)
        self.talk.grid(row=1, column=2, padx=(8, 16), pady=(0, 10))
        options = ctk.CTkFrame(self.chat, fg_color="transparent")
        options.grid(row=2, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 14))
        self.control = ctk.CTkSwitch(options, text="Let IRIS use the mouse and keyboard",
                                     font=(FONT, 12), text_color=MUTED, progress_color=ACCENT)
        self.control.select()
        self.control.pack(side="left")
        ctk.CTkButton(options, text="Clear conversation", width=120, height=26, font=(FONT, 12),
                      fg_color="transparent", text_color=MUTED, hover_color=PANEL,
                      command=self._clear).pack(side="right")

        self.steer_note = ctk.CTkButton(options, text="", height=26, font=(FONT, 12),
                                        fg_color="#0f766e", hover_color="#115e59",
                                        text_color="#ffffff", command=lambda: self._steer(None))
        self.settings_page = SettingsPage(self, on_saved=self.apply_settings)
        self.routines_page = RoutinesPage(self, self._routines, self._run_routine)
        self.show("Chat")

    def _build_strip(self):
        """Status strip: always on top, never in screenshots."""
        self.strip = strip = ctk.CTkToplevel(self, fg_color=PANEL)
        strip.withdraw()
        strip.overrideredirect(True)
        strip.attributes("-topmost", True)
        self.strip_text = ctk.CTkLabel(strip, text="", font=(FONT, 13), text_color=TEXT,
                                       wraplength=520, justify="left")
        self.strip_text.pack(side="left", padx=(16, 12), pady=10)
        self.deny = ctk.CTkButton(strip, text="Don't", width=70, height=32, font=(FONT, 13),
                                  fg_color="transparent", border_width=1, border_color=MUTED,
                                  text_color=TEXT, hover_color=SURFACE,
                                  command=lambda: self._answer(False))
        self.allow = ctk.CTkButton(strip, text="Allow", width=70, height=32, font=(FONT, 13, "bold"),
                                   fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT,
                                   command=lambda: self._answer(True))
        hide_from_capture(strip)

    def _build_quick_bar(self):
        self.quick = quick = ctk.CTkToplevel(self, fg_color=PANEL)
        quick.withdraw()
        quick.overrideredirect(True)
        quick.attributes("-topmost", True)
        self.quick_entry = ctk.CTkEntry(quick, width=620, height=50, font=(FONT, 16), border_width=0,
                                        placeholder_text="What should IRIS do?")
        self.quick_entry.pack(padx=8, pady=8)
        self.quick_entry.bind("<Return>", lambda _e: self._send_quick())
        self.quick_entry.bind("<Escape>", lambda _e: quick.withdraw())
        quick.bind("<FocusOut>", lambda _e: self.after(150, self._hide_quick_if_left))
        hide_from_capture(quick)

    def show(self, page: str):
        self.tabs.set(page)
        pages = {"Chat": self.chat, "Routines": self.routines_page, "Settings": self.settings_page}
        for other in pages.values():
            other.grid_forget()
        pages[page].grid(row=0, column=1, sticky="nsew")

    # ── Settings ────────────────────────────────────────────────

    def apply_settings(self):
        ctk.set_appearance_mode(settings.theme)
        self.attributes("-topmost", settings.always_on_top)
        model = settings.model or PROVIDERS[settings.provider].model or "no model chosen"
        self.model_label.configure(text=f"{settings.provider}  ·  {model}")
        problem = self._register_hotkeys()
        self.hint.configure(text=problem or (
            f"{pretty_hotkey(settings.hotkey_open)} opens the quick bar.\n"
            f"{pretty_hotkey(settings.hotkey_stop)}, or Esc twice while IRIS is acting, stops it."))

    def _register_hotkeys(self) -> str:
        from pynput import keyboard
        if self._hotkeys:
            self._hotkeys.stop()
            self._hotkeys = None
        try:
            self._hotkeys = keyboard.GlobalHotKeys({
                settings.hotkey_open: lambda: self.post(self._open_quick),
                settings.hotkey_stop: self.manager.cancel,
            })
            self._hotkeys.start()
            return ""
        except ValueError as exc:
            logger.error("Bad hotkey: %s", exc)
            return "A hotkey in Settings isn't valid, so hotkeys are off."

    # ── Sending ─────────────────────────────────────────────────

    def _send_from(self, entry):
        text = entry.get().strip()
        if text:
            entry.delete(0, "end")
            task = self._steering
            if entry is self.entry and task and task.active:
                task.agent.steer(text)
                self._append(f"\nYou added: {text}\n", self._marks[task.id])
                self._steer(None)
            else:
                self._submit(text)

    def _submit(self, text: str):
        hide_from_capture(self)       # so IRIS sees what is behind its own window
        self.manager.submit(text, control=bool(self.control.get()))

    def _steer(self, task: Optional[Task]):
        """Send the next message to a running task instead of starting a new one."""
        self._steering = task
        if task:
            self.show("Chat")
            self.steer_note.configure(text=f"Adjusting: {task.goal[:40]}   ✕")
            self.steer_note.pack(side="left", padx=12)
            self.entry.focus_set()
        else:
            self.steer_note.pack_forget()

    def _run_routine(self, routine: routines.Routine):
        self.show("Chat")
        self._submit(routine.goal)

    def _run_due_routines(self):
        now = datetime.now()
        for routine in routines.due(self._routines, now):
            routine.last_run = now.date().isoformat()
            routines.save(self._routines)
            self._run_routine(routine)

    def _open_quick(self):
        width = self.quick.winfo_reqwidth()
        self.quick.geometry(f"+{(self.winfo_screenwidth() - width) // 2}+120")
        self.quick.deiconify()
        self.quick.lift()
        self.quick.focus_force()
        self.quick_entry.focus_force()

    def _hide_quick_if_left(self):
        # Focus also "leaves" the window when it moves to the entry inside it.
        focused = self.focus_get()
        if focused is None or focused.winfo_toplevel() is not self.quick:
            self.quick.withdraw()

    def _send_quick(self):
        self.quick.withdraw()
        self._send_from(self.quick_entry)

    def _talk(self):
        self.talk.configure(state="disabled", text="Listening")

        def work():
            try:
                from core.voice import listen_once
                text, problem = listen_once(), ""
            except Exception as exc:
                logger.exception("Voice input failed")
                text, problem = "", f"Voice input isn't available: {exc}"
            self.post(lambda: self._heard(text, problem))

        threading.Thread(target=work, daemon=True).start()

    def _heard(self, text: str, problem: str):
        self.talk.configure(state="normal", text="Talk")
        if text:
            self._submit(text)
        else:
            self._append(f"\n{problem or 'I did not hear anything. Try again.'}\n")

    # ── Conversation log ────────────────────────────────────────

    def _welcome(self):
        self._append("Ask about anything on your screen, or give IRIS something to do.\n"
                     "Send more requests while one is running: answers and searches run side by "
                     "side, and tasks that need the mouse take turns.\n")

    def _clear(self):
        if any(t.active for t in self.manager.tasks.values()):
            return
        self.manager.clear_history()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        for row in self._rows.values():
            row.destroy()
        self._rows.clear()
        self.no_tasks.grid(sticky="ew", padx=4)
        self._welcome()

    def _append(self, text: str, mark: Optional[str] = None, tag: str = "text"):
        """Insert at a task's own position, so parallel tasks don't interleave."""
        at_bottom = self.log.yview()[1] > 0.98
        self.log.configure(state="normal")
        self.log.insert(mark or "end-1c", text, tag)
        self.log.configure(state="disabled")
        if at_bottom:
            self.log.see("end")

    # ── Events from workers ─────────────────────────────────────

    def post(self, call):
        self._calls.put(call)

    def _on_event(self, kind, task, data):
        self.post(lambda: self._handle(kind, task, data))

    def _drain(self):
        try:
            while True:
                self._calls.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            logger.exception("UI update failed")
        if not self._closing:
            self.after(30, self._drain)

    def _tick(self):
        for row in self._rows.values():
            if row.task.active:
                row.refresh()
        self._run_due_routines()
        if not self._closing:
            self.after(1000, self._tick)

    def _handle(self, kind: str, task: Task, data):
        if kind == "queued":
            self.no_tasks.grid_forget()
            self._rows[task.id] = row = TaskRow(self.task_list, task, self.manager.cancel, self._steer)
            row.grid(sticky="ew", padx=4, pady=(0, 12))
            self._append(f"\nYou: {task.goal}\n")
            mark = self._marks[task.id] = f"task{task.id}"
            self._append("\n")
            self.log.mark_set(mark, "end-2c")
            self.log.mark_gravity(mark, "right")
            return
        mark = self._marks.get(task.id)
        if kind == "text":
            self._append(data, mark)
        elif kind == "step":
            action, result = data
            line = action if result == "ok" else f"{action}: {' '.join(result.split())[:160]}"
            self._append(f"\n› {line}\n", mark, "step")
            if task.agent._owns_desktop and not self._prompts:
                self._show_strip(f"IRIS: {action[:90]}")
        elif kind == "finished":
            if self._prompts.pop(task.id, None):
                self._next_prompt()
            if self._steering is task:
                self._steer(None)
            if not any(t.active for t in self.manager.tasks.values()):
                hide_from_capture(self, False)
            if task.status != "done":
                self._append(task.result, mark)
            self._append("\n", mark)
            if task.status == "done" and settings.speak_replies:
                from core.voice import speak_async
                speak_async(task.result)
        self._rows[task.id].refresh()

    def _on_desktop(self, active: bool) -> bool:
        """
        Worker thread. Returns once the window is out of the way, so the first
        click can't land on it. On Windows it was never in the screenshot;
        elsewhere the model must look again.
        """
        if self._closing:
            return False
        done = threading.Event()
        self.post(lambda: (self._desktop_changed(active), done.set()))
        if active:
            done.wait(2)
        return active and platform.system() != "Windows" and not self._was_minimized

    def _highlight(self, left, top, width, height, label, seconds=6):
        """A box of four thin windows, so clicks inside it still reach the app."""
        edge, parts = 4, []
        for w, h, x, y in ((width, edge, left, top), (width, edge, left, top + height - edge),
                           (edge, height, left, top), (edge, height, left + width - edge, top)):
            part = tk.Toplevel(self, bg="#f59e0b")
            part.overrideredirect(True)
            part.attributes("-topmost", True)
            part.geometry(f"{max(w, edge)}x{max(h, edge)}{x:+d}{y:+d}")
            parts.append(part)
        if label:
            note = tk.Toplevel(self, bg="#f59e0b")
            note.overrideredirect(True)
            note.attributes("-topmost", True)
            tk.Label(note, text=label, bg="#f59e0b", fg="#1c1300", font=(FONT, 11, "bold"),
                     wraplength=360, justify="left", padx=8, pady=4).pack()
            note.update_idletasks()
            y = top + height + 4
            if y + note.winfo_reqheight() > self.winfo_screenheight():
                y = top - note.winfo_reqheight() - 4
            note.geometry(f"{left:+d}{y:+d}")
            parts.append(note)
        for part in parts:
            hide_from_capture(part)
            part.after(seconds * 1000, part.destroy)

    def _desktop_changed(self, active: bool):
        if active:
            self._was_minimized = self.state() == "iconic"
            self.iconify()       # get out of the way of the clicks
            self.update_idletasks()
            self._show_strip("IRIS is using the mouse and keyboard")
        else:
            self.strip.withdraw()
            if not self._was_minimized:
                self.deiconify()

    # ── Strip and approvals ─────────────────────────────────────

    def _show_strip(self, text: str, asking: bool = False):
        for button in (self.deny, self.allow):
            button.pack_forget()
        if asking:
            self.allow.pack(side="right", padx=(0, 12), pady=10)
            self.deny.pack(side="right", padx=(0, 8), pady=10)
        else:
            text += f"   ({pretty_hotkey(settings.hotkey_stop)} or Esc twice to stop)"
        self.strip_text.configure(text=text)
        self.strip.update_idletasks()
        width = self.strip.winfo_reqwidth()
        self.strip.geometry(f"{width}x{self.strip.winfo_reqheight()}"
                            f"+{(self.winfo_screenwidth() - width) // 2}+8")
        self.strip.deiconify()
        self.strip.lift()

    def _on_confirm(self, task: Task, action: str) -> bool:
        """Runs on the worker thread: ask, then wait for a click or for Stop."""
        answered = threading.Event()
        reply = {"ok": False}
        self.post(lambda: self._ask(task, action, answered, reply))
        while not answered.wait(0.05):
            if task.agent._cancel.is_set():
                raise Cancelled("stopped by user")
        # Let the prompt disappear before the approved click lands.
        gone = threading.Event()
        self.post(gone.set)
        gone.wait(1)
        return reply["ok"]

    def _ask(self, task, action, answered, reply):
        self._prompts[task.id] = (action, answered, reply)
        self._next_prompt()

    def _next_prompt(self):
        if self._prompts:
            action = next(iter(self._prompts.values()))[0]
            self._show_strip(f"Allow IRIS to do this?\n{action[:300]}", asking=True)
        else:
            self.strip.withdraw()

    def _answer(self, ok: bool):
        if self._prompts:
            task_id = next(iter(self._prompts))
            _action, answered, reply = self._prompts.pop(task_id)
            reply["ok"] = ok
            self._next_prompt()
            self.update_idletasks()
            answered.set()

    # ── Closing ─────────────────────────────────────────────────

    def close(self):
        self._closing = True
        self.manager.cancel()
        if self._hotkeys:
            self._hotkeys.stop()
        self.destroy()


def run_app():
    App().mainloop()
