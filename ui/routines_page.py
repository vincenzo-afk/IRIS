"""
IRIS — Routines page
=====================
"""

import customtkinter as ctk

from core import routines
from ui.settings_page import ACCENT, MUTED, PANEL, TEXT


class RoutinesPage(ctk.CTkScrollableFrame):
    def __init__(self, app, items, on_run):
        super().__init__(app, fg_color="transparent")
        self.items = items
        self.on_run = on_run
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self, text="Routines", font=("Segoe UI", 16, "bold"), text_color=TEXT).grid(
            sticky="w", padx=16, pady=(20, 0))
        ctk.CTkLabel(self, text="Save something you ask for often. With a time set, it runs daily "
                                "while IRIS is open. It still asks before important actions.",
                     text_color=MUTED, wraplength=560, justify="left").grid(sticky="w", padx=16, pady=(0, 12))
        form = ctk.CTkFrame(self, fg_color=PANEL)
        form.grid(sticky="ew", padx=16)
        form.grid_columnconfigure(1, weight=1)
        self.name, self.goal, self.time = ctk.CTkEntry(form), ctk.CTkEntry(form), ctk.CTkEntry(form, width=90)
        for row, (label, entry) in enumerate((("Name", self.name), ("What to do", self.goal),
                                              ("Time (optional, e.g. 09:00)", self.time))):
            ctk.CTkLabel(form, text=label, text_color=TEXT).grid(row=row, column=0, sticky="w", padx=12, pady=6)
            entry.grid(row=row, column=1, columnspan=1 if row == 2 else 3,
                       sticky="w" if row == 2 else "ew", padx=(0, 12), pady=6)
        self.weekdays = ctk.CTkCheckBox(form, text="Weekdays only", text_color=TEXT, fg_color=ACCENT)
        self.weekdays.grid(row=2, column=2, padx=12, pady=6)
        ctk.CTkButton(form, text="Save routine", fg_color=ACCENT, text_color=("#ffffff", "#06211e"),
                      command=self._add).grid(row=2, column=3, padx=12, pady=(6, 12))
        self.problem = ctk.CTkLabel(self, text="", text_color=MUTED)
        self.problem.grid(sticky="w", padx=16)
        self.list = ctk.CTkFrame(self, fg_color="transparent")
        self.list.grid(sticky="ew", padx=16)
        self.list.grid_columnconfigure(0, weight=1)
        self._show()

    def _add(self):
        goal, time = self.goal.get().strip(), self.time.get().strip()
        if not goal:
            self.problem.configure(text="Describe what IRIS should do.")
            return
        if time and not routines.valid_time(time):
            self.problem.configure(text="Write the time as HH:MM in 24-hour form, e.g. 09:00.")
            return
        self.items.append(routines.Routine(
            self.name.get().strip() or goal[:40], goal, time, bool(self.weekdays.get())))
        routines.save(self.items)
        for entry in (self.name, self.goal, self.time):
            entry.delete(0, "end")
        self.problem.configure(text="Saved")
        self._show()

    def _delete(self, routine):
        self.items.remove(routine)
        routines.save(self.items)
        self._show()

    def _show(self):
        for child in self.list.winfo_children():
            child.destroy()
        for routine in self.items:
            card = ctk.CTkFrame(self.list, fg_color=PANEL)
            card.grid(sticky="ew", pady=4)
            card.grid_columnconfigure(0, weight=1)
            when = "Runs when you press Run"
            if routine.time:
                when = f"{'Weekdays' if routine.weekdays_only else 'Every day'} at {routine.time}"
            ctk.CTkLabel(card, text=routine.name, text_color=TEXT, anchor="w",
                         font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 0))
            ctk.CTkLabel(card, text=f"{when}  ·  {routine.goal}", text_color=MUTED, anchor="w",
                         wraplength=420, justify="left").grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))
            for column, (text, command) in enumerate((("Run", self.on_run), ("Delete", self._delete)), 1):
                ctk.CTkButton(card, text=text, width=64, fg_color="transparent", border_width=1,
                              border_color=MUTED, text_color=TEXT,
                              command=lambda c=command, r=routine: c(r)).grid(
                    row=0, column=column, rowspan=2, padx=(0, 10))
