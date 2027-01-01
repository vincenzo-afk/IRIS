"""
IRIS — Settings page
=====================
"""

import threading

import customtkinter as ctk

from config import settings
from core.llm import LLM, LLMError, PROVIDERS, get_api_key, save_api_key, user_message

MUTED = ("#5b6b69", "#8fa3a0")
TEXT = ("#16201f", "#e6edec")
PANEL = ("#ffffff", "#1d2325")
ACCENT = ("#0f766e", "#2dd4bf")

# (settings attribute, label, kind or list of choices, help text)
SECTIONS = [
    ("Behaviour", [
        ("user_name", "Your name", "text", ""),
        ("instructions", "Standing instructions", "long", "Added to every request, e.g. tone or favourite apps."),
        ("confirm", "Ask before", ["important", "every action"],
         "Important relies on the AI noticing risky steps. Every action always asks."),
        ("yield_to_user", "Pause when I use the mouse or keyboard", "switch", "Windows only."),
        ("max_steps", "Step limit per task", (5, 100), ""),
        ("parallel_tasks", "Tasks at once", (1, 8), ""),
        ("use_memory", "Remember past sessions", "switch", ""),
    ]),
    ("Speed and accuracy", [
        ("reasoning", "Thinking", ["default", "none", "minimal", "low", "medium", "high"],
         "Lower is faster. If a model rejects the level, its own default is used."),
        ("use_elements", "Click by button name", "switch",
         "Reads button names and exact positions from the app in front. Windows only."),
        ("image_width", "Screenshot width", (800, 2560), "Smaller is faster, larger reads small text better."),
        ("image_quality", "Screenshot quality", (40, 95), ""),
        ("coordinates", "Click coordinates", ["auto", "normalized", "pixels"],
         "If clicks land in the wrong place with your model, switch this."),
    ]),
    ("Voice", [
        ("speak_replies", "Speak replies", "switch", ""),
        ("tts_engine", "Voice engine", ["pyttsx3", "elevenlabs", "gtts"], ""),
    ]),
    ("Window", [
        ("theme", "Theme", ["dark", "light", "system"], ""),
        ("always_on_top", "Keep window on top", "switch", ""),
        ("hotkey_open", "Quick bar hotkey", "text", ""),
        ("hotkey_stop", "Stop hotkey", "text", ""),
    ]),
]


class SettingsPage(ctk.CTkScrollableFrame):
    def __init__(self, app, on_saved):
        super().__init__(app, fg_color="transparent")
        self.app = app
        self.on_saved = on_saved
        self.read = {}                   # attribute -> function returning its edited value
        self.grid_columnconfigure(1, weight=1)
        self._row = 0
        self._build_provider()
        for title, items in SECTIONS:
            self._heading(title)
            for name, label, kind, help_text in items:
                self._field(name, label, kind, help_text)
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.grid(row=self._next(), column=0, columnspan=2, sticky="ew", padx=16, pady=20)
        ctk.CTkButton(buttons, text="Save settings", height=38, fg_color=ACCENT,
                      text_color=("#ffffff", "#06211e"), command=self.save).pack(side="left")
        self.saved = ctk.CTkLabel(buttons, text="", text_color=MUTED)
        self.saved.pack(side="left", padx=12)

    # ── Building ────────────────────────────────────────────────

    def _next(self) -> int:
        self._row += 1
        return self._row

    def _heading(self, text):
        ctk.CTkLabel(self, text=text, font=("Segoe UI", 16, "bold"), text_color=TEXT).grid(
            row=self._next(), column=0, columnspan=2, sticky="w", padx=16, pady=(20, 6))

    def _place(self, label, widget, help_text="", stretch=True):
        row = self._next()
        ctk.CTkLabel(self, text=label, text_color=TEXT).grid(
            row=row, column=0, sticky="nw", padx=(16, 20), pady=6)
        widget.grid(row=row, column=1, sticky="ew" if stretch else "w", padx=(0, 16), pady=6)
        if help_text:
            ctk.CTkLabel(self, text=help_text, text_color=MUTED, font=("Segoe UI", 12), height=16,
                         wraplength=440, justify="left").grid(
                row=self._next(), column=1, sticky="w", padx=(0, 16), pady=(0, 6))

    def _field(self, name, label, kind, help_text):
        value = getattr(settings, name)
        if kind == "switch":
            widget = ctk.CTkSwitch(self, text="", progress_color=ACCENT)
            (widget.select if value else widget.deselect)()
            self.read[name] = lambda: bool(widget.get())
            self._place(label, widget, help_text, stretch=False)
        elif kind == "long":
            widget = ctk.CTkTextbox(self, height=80, fg_color=PANEL, border_width=1, wrap="word")
            widget.insert("1.0", value)
            self.read[name] = lambda: widget.get("1.0", "end").strip()
            self._place(label, widget, help_text)
        elif isinstance(kind, list):
            widget = ctk.CTkOptionMenu(self, values=kind, fg_color=PANEL, text_color=TEXT,
                                       button_color=PANEL, button_hover_color=MUTED)
            widget.set(value)
            self.read[name] = widget.get
            self._place(label, widget, help_text, stretch=False)
        elif isinstance(kind, tuple):
            frame = ctk.CTkFrame(self, fg_color="transparent")
            number = ctk.CTkLabel(frame, text=str(value), width=48, text_color=TEXT)
            widget = ctk.CTkSlider(frame, from_=kind[0], to=kind[1], button_color=ACCENT,
                                   number_of_steps=min(kind[1] - kind[0], 88),
                                   command=lambda v: number.configure(text=str(round(v))))
            widget.set(value)
            widget.pack(side="left", fill="x", expand=True)
            number.pack(side="left", padx=(8, 0))
            self.read[name] = lambda: round(widget.get())
            self._place(label, frame, help_text)
        else:
            widget = ctk.CTkEntry(self)
            widget.insert(0, value)
            self.read[name] = lambda: widget.get().strip()
            self._place(label, widget, help_text)

    def _build_provider(self):
        self._heading("AI provider")
        self.provider = ctk.CTkOptionMenu(self, values=list(PROVIDERS), fg_color=PANEL, text_color=TEXT,
                                          button_color=PANEL, button_hover_color=MUTED,
                                          command=self._provider_changed)
        self.provider.set(settings.provider)
        self._place("Provider", self.provider, stretch=False)
        self.key = ctk.CTkEntry(self, show="•")
        self._place("API key", self.key, "Kept in your system keychain, never in the settings file.")
        self.model = ctk.CTkComboBox(self, values=[""])
        self._place("Model", self.model, "Pick one that supports images and tool calling.")
        self.base_url = ctk.CTkEntry(self)
        self._place("Base URL", self.base_url, "Any OpenAI-compatible server works.")
        row = ctk.CTkFrame(self, fg_color="transparent")
        for text, command in (("Load models", self._load_models), ("Test connection", self._test)):
            ctk.CTkButton(row, text=text, width=120, fg_color="transparent", border_width=1,
                          border_color=MUTED, text_color=TEXT, hover_color=PANEL,
                          command=command).pack(side="left", padx=(0, 8))
        self._place("", row)
        self.result = ctk.CTkLabel(self, text="", text_color=MUTED, wraplength=440, justify="left")
        self._place("", self.result, stretch=False)
        self._provider_changed(settings.provider, settings.model, settings.base_url)

    def _provider_changed(self, name, model="", base_url=""):
        preset = PROVIDERS[name]
        self.model.configure(values=[preset.model] if preset.model else [""])
        self.model.set(model or preset.model)
        self.base_url.delete(0, "end")
        self.base_url.insert(0, base_url or preset.base_url)
        self.key.configure(state="normal")
        self.key.delete(0, "end")
        if not preset.key_env:
            hint = "Not needed"
        else:
            hint = "Saved (type to replace)" if get_api_key(name) else "Paste your key"
        self.key.configure(placeholder_text=hint)
        if not preset.key_env:
            self.key.configure(state="disabled")
        self.result.configure(text="")

    # ── Actions ─────────────────────────────────────────────────

    def _client(self) -> LLM:
        return LLM(self.provider.get(), self.base_url.get().strip(), self.model.get().strip(),
                   self.key.get().strip() or None, self.read["reasoning"]())

    def _in_background(self, label, work, done):
        """Run work(client) off the UI thread and show what it returned."""
        try:
            client = self._client()
        except LLMError as exc:
            self.result.configure(text=str(exc))
            return
        self.result.configure(text=label)

        def run():
            try:
                value = work(client)
                self.app.post(lambda: done(value))
            except LLMError as exc:
                text = str(exc)
                self.app.post(lambda: self.result.configure(text=text))

        threading.Thread(target=run, daemon=True).start()

    def _load_models(self):
        def done(models):
            self.model.configure(values=models or [""])
            self.result.configure(text=f"{len(models)} models found. Open the Model list to pick one.")
        self._in_background("Loading models…", lambda client: client.models(), done)

    def _test(self):
        """One real request with an image and a tool, which is what IRIS needs."""
        def work(client):
            import time
            from core.agent import INFO_TOOLS
            from core.vision import encode_jpeg
            from PIL import Image
            image = encode_jpeg(Image.new("RGB", (64, 64), "red"))
            started = time.perf_counter()
            reply = client.complete(
                [user_message("What colour is this image? One word, no tools.", image)], INFO_TOOLS)
            return f"Works: answered “{reply['content'].strip()[:60]}” in {time.perf_counter() - started:.1f}s."
        self._in_background("Testing…", work, lambda text: self.result.configure(text=text))

    def save(self):
        provider = self.provider.get()
        key = self.key.get().strip()
        if key and PROVIDERS[provider].key_env:
            try:
                save_api_key(provider, key)
            except Exception as exc:
                self.saved.configure(text=f"Could not store the key: {exc}. "
                                          f"Set {PROVIDERS[provider].key_env} in .env instead.")
                return
        for name, read in self.read.items():
            setattr(settings, name, read())
        base_url = self.base_url.get().strip().rstrip("/")
        settings.provider = provider
        settings.model = self.model.get().strip()
        settings.base_url = "" if base_url == PROVIDERS[provider].base_url else base_url
        settings.save()
        self._provider_changed(provider, settings.model, settings.base_url)
        self.saved.configure(text="Saved")
        self.after(2500, lambda: self.saved.configure(text=""))
        self.on_saved()
