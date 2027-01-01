"""
╔══════════════════════════════════════════════════════════╗
║           IRIS — Intelligent Real-time Interactive System ║
║                     Entry Point                          ║
╚══════════════════════════════════════════════════════════╝

Usage:
    python main.py                  → Desktop app
    python main.py --mode watch     → Silent screen-watching
    python main.py --mode chat      → Conversational mode
    python main.py --mode teach     → Cursor-overlay teach mode
    python main.py --mode do        → Give a one-shot autonomous task
    python main.py --mode voice     → Voice-only interaction
"""

import argparse
import logging
import os
import sys
import threading
import time
from typing import Optional

# ── Logging setup ──────────────────────────────────────────────
from config import LOGS_DIR, settings

_console = logging.StreamHandler(sys.stdout)
_console.setLevel(logging.WARNING)      # details go to logs/iris.log
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        _console,
        logging.FileHandler(os.path.join(LOGS_DIR, "iris.log"), encoding="utf-8"),
    ],
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("IRIS")


def _confirm_in_terminal(action: str) -> bool:
    return input(f"\n[IRIS] Allow this? {action} [y/N] ").strip().lower() in ("y", "yes")


def _confirm_by_voice(action: str) -> bool:
    from core.voice import listen_once, speak
    speak(f"Should I do this? {action}. Say yes or no.")
    words = listen_once().lower().replace(",", " ").replace(".", " ").split()
    return "yes" in words and "no" not in words


class IRIS:
    """
    Top-level orchestrator.
    Initializes all modules and routes between operational modes.
    """

    def __init__(self):
        self.mode: str = "chat"
        self.screen_watcher = None
        self.voice_listener = None
        self.cursor_widget = None
        self.teach_mode = None
        self.agent = None
        self._shutdown_event = threading.Event()

    # ── Initialization ──────────────────────────────────────────

    def _init_screen_watcher(self):
        from core.vision import ScreenWatcher
        self.screen_watcher = ScreenWatcher(
            on_update=lambda desc, img: logger.debug("Screen: %s…", desc[:60])
        )
        self.screen_watcher.start()
        logger.info("Screen watcher online")

    def _init_overlay(self):
        from overlay.cursor_widget import CursorWidget
        self.cursor_widget = CursorWidget()
        self.cursor_widget.start()
        logger.info("Cursor overlay online")

    def _init_teach(self):
        if self.cursor_widget is None:
            self._init_overlay()
        from overlay.teach_mode import TeachMode
        self.teach_mode = TeachMode(self.cursor_widget)
        self.teach_mode.start()
        logger.info("Teach mode online")

    def _init_agent(self, control=True, on_confirm=None):
        from core.agent import IRISAgent
        if control:
            from core.elements import warm_up
            warm_up()
        self.agent = IRISAgent(control=control, on_confirm=on_confirm)
        logger.info("Agent brain online")

    def _init_voice(self, on_command):
        from core.voice import VoiceListener
        self.voice_listener = VoiceListener(on_command=on_command)
        self.voice_listener.start()
        logger.info("Voice listener online")

    # ── Modes ───────────────────────────────────────────────────

    def run_watch_mode(self):
        """Silently watch the screen. CTRL+C to exit."""
        logger.info("=== IRIS: WATCH MODE ===")
        self._init_screen_watcher()

        print("\n[IRIS] WATCH MODE active. Monitoring your screen silently.")
        print("[IRIS] Press CTRL+C to exit.\n")

        try:
            while not self._shutdown_event.is_set():
                ctx = " ".join(self.screen_watcher.latest_description.split())
                print(f"\r[SCREEN] {ctx[:100]:<100}", end="", flush=True)
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    def run_chat_mode(self):
        """Text-based conversational chat with memory and screen awareness."""
        from core.llm import LLMError

        logger.info("=== IRIS: CHAT MODE ===")
        self._init_agent(control=False)

        print("\n╔════════════════════════════════╗")
        print("║     IRIS — CHAT MODE           ║")
        print("║  Type your message or 'quit'   ║")
        print("╚════════════════════════════════╝\n")

        while True:
            try:
                user_input = input("You: ").strip()
            except (KeyboardInterrupt, EOFError):
                break

            if user_input.lower() in ("quit", "exit", "bye"):
                break

            if not user_input:
                continue

            print("\nIRIS: ", end="", flush=True)
            try:
                response = self.agent.run(
                    user_input, on_text=lambda text: print(text, end="", flush=True))
            except LLMError as exc:
                print(exc, "\n")
                continue
            print("\n")
            if settings.speak_replies:
                from core.voice import speak_async
                speak_async(response)

    def run_teach_mode(self):
        """Overlay explains whatever the cursor hovers over."""
        logger.info("=== IRIS: TEACH MODE ===")
        self._init_overlay()
        self._init_teach()

        print("\n[IRIS] TEACH MODE active.")
        print("[IRIS] Hover your cursor over any UI element to get an explanation.")
        print("[IRIS] Press CTRL+C to exit.\n")

        try:
            self._shutdown_event.wait()
        except KeyboardInterrupt:
            pass

    def run_do_mode(self, goal: Optional[str] = None):
        """Autonomous task execution mode."""
        from core.llm import Cancelled, LLMError

        logger.info("=== IRIS: DO MODE ===")
        self._init_agent(on_confirm=_confirm_in_terminal)

        if not goal:
            print("\n[IRIS] DO MODE — What should I do for you?")
            goal = input("Task: ").strip()

        if not goal:
            print("[IRIS] No task given. Exiting.")
            return

        print(f"\n[IRIS] Executing: {goal}")
        print("[IRIS] Push the mouse into the top-left corner to stop.\n")

        def on_step(step, action, result):
            print(f"  Step {step}: {action} → {result[:80]}")

        try:
            result = self.agent.run(goal, on_step=on_step)
        except (Cancelled, LLMError) as exc:
            result = f"Stopped: {exc}"
        print(f"\n[IRIS] {result}\n")

    def run_voice_mode(self):
        """Wake-word driven voice interaction."""
        from core.llm import Cancelled, LLMError
        from core.voice import speak

        logger.info("=== IRIS: VOICE MODE ===")
        self._init_agent(on_confirm=_confirm_by_voice)
        self._init_overlay()

        speak("IRIS voice mode activated. Say 'Hey IRIS' followed by your command.")
        print("\n[IRIS] VOICE MODE — Listening for 'Hey IRIS...'")

        def on_command(text: str):
            print(f"\n[IRIS] Heard: {text}")
            if self.cursor_widget:
                self.cursor_widget.show_message(f"🎤 {text}")

            try:
                response = self.agent.run(text)
            except (Cancelled, LLMError) as exc:
                response = str(exc)
            print(f"[IRIS] {response}")
            if self.cursor_widget:
                self.cursor_widget.show_message(f"💬 {response[:120]}")
            speak(response)

        self._init_voice(on_command)

        try:
            while not self._shutdown_event.is_set():
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    # ── Shutdown ────────────────────────────────────────────────

    def shutdown(self):
        logger.info("Shutting down IRIS…")
        self._shutdown_event.set()
        if self.screen_watcher:
            self.screen_watcher.stop()
        if self.voice_listener:
            self.voice_listener.stop()
        if self.teach_mode:
            self.teach_mode.stop()
        if self.cursor_widget:
            self.cursor_widget.stop()
        logger.info("IRIS offline.")


# ──────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────

BANNER = r"""
 ██╗██████╗ ██╗███████╗
 ██║██╔══██╗██║██╔════╝
 ██║██████╔╝██║███████╗
 ██║██╔══██╗██║╚════██║
 ██║██║  ██║██║███████║
 ╚═╝╚═╝  ╚═╝╚═╝╚══════╝
 Intelligent Real-time Interactive System
"""


def main():
    parser = argparse.ArgumentParser(
        description="IRIS — AI Desktop Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--mode",
        choices=["app", "watch", "chat", "teach", "do", "voice"],
        default="app",
        help="Operational mode to start in",
    )
    parser.add_argument(
        "--task",
        type=str,
        default=None,
        help="Task description for --mode do",
    )
    args = parser.parse_args()

    if args.mode == "app" and args.task is None:
        from ui.app import run_app
        run_app()
        return

    print(BANNER)
    iris = IRIS()

    try:
        if args.mode == "watch":
            iris.run_watch_mode()
        elif args.mode == "chat":
            iris.run_chat_mode()
        elif args.mode == "teach":
            iris.run_teach_mode()
        elif args.mode in ("do", "app"):      # --task alone means "do"
            iris.run_do_mode(goal=args.task)
        elif args.mode == "voice":
            iris.run_voice_mode()
    finally:
        iris.shutdown()


if __name__ == "__main__":
    main()
