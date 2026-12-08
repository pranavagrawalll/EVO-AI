from __future__ import annotations

import argparse
import re
import sys
import threading
import time
import traceback
from pathlib import Path

import sounddevice as sd


# ============================================================
# PROJECT PATH
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ============================================================
# PROJECT IMPORTS
# ============================================================

from src.brain.local_brain import LocalBrain
from src.core.bootstrap import ensure_local_models, ensure_voice_enrollment
from src.core.config import APP_NAME, APP_VERSION

from src.automation.action_planner import ActionPlanner
from src.automation.mac_controller import MacController
from src.automation.screen_interaction import ScreenInteraction
from src.automation.screen_reader import ScreenReader
from src.automation.user_takeover_monitor import UserTakeoverMonitor

from src.ui.evo_overlay import EvoOverlay

from src.voice.speaker_verification import SpeakerVerification
from src.voice.text_to_speech import TextToSpeech
from src.voice.voice_manager import VoiceManager
from src.voice.wake_word import WakeWordDetector


# ============================================================
# EVO RUNTIME
# ============================================================

class EVORuntime:
    """Coordinate wake word, verification, listening, TTS feedback, execution, and UI."""

    STOP_PHRASES = {
        "stop listening",
        "stop listening evo",
        "evo stop",
        "stop evo",
        "thank you evo",
        "thanks evo",
        "goodbye evo",
        "go to sleep evo",
        "sleep evo",
        "shukriya evo",
        "bas evo",
        "band ho jao evo",
        "so jao evo",
        "ab ruk jao evo",
        "ruk jao evo",
        "stop evil",
        "bye evo",
    }

    EXIT_PHRASES = {
        "shut down evo",
        "shutdown evo",
        "exit evo",
        "quit evo",
        "close evo",
        "turn off evo",
        "evo band karo",
    }

    SCREEN_COMMANDS = {
        "read screen",
        "read my screen",
        "what is on my screen",
        "whats on my screen",
        "screen read karo",
        "screen par kya hai",
        "screen pe kya hai",
    }

    CONFIRM_YES_WORDS = {
        "yes",
        "yeah",
        "yep",
        "confirm",
        "confirmed",
        "proceed",
        "ok",
        "okay",
        "sure",
        "do it",
        "haan",
        "han",
        "ha",
        "kar do",
        "kardo",
        "theek hai",
        "thik hai",
    }

    def __init__(self, overlay: EvoOverlay | None = None):
        self.overlay = overlay

        self.shutdown_event = threading.Event()
        self.session_cancel_event = threading.Event()

        self.brain = LocalBrain()

        self.controller = MacController()
        self.controller.set_cancel_event(self.session_cancel_event)

        self.screen_reader = ScreenReader(self.controller)
        self.screen_interaction = ScreenInteraction(
            self.controller,
            self.screen_reader,
        )
        self.planner = ActionPlanner(
            self.brain,
            self.controller,
            screen_interaction=self.screen_interaction,
        )

        self.voice_manager = VoiceManager()
        self.wake_detector = WakeWordDetector()
        self.speaker_verification = SpeakerVerification()
        self.tts = TextToSpeech(rate=205)

        self.takeover_monitor = UserTakeoverMonitor(
            automation_is_active=lambda: self.controller.automation_active
        )

        self.initialized = False

    def _ui_show(self, state: str, subtitle: str = "", level: float = 0.0):
        if self.overlay is not None:
            self.overlay.show(state=state, subtitle=subtitle, level=level)

    def _ui_update(
        self,
        state: str | None = None,
        subtitle: str | None = None,
        level: float | None = None,
    ):
        if self.overlay is not None:
            self.overlay.update(state=state, subtitle=subtitle, level=level)

    def _ui_hide(self):
        if self.overlay is not None:
            self.overlay.hide()

    def speak(self, text: str, cancel_event: threading.Event | None = None):
        """Speak short feedback aloud via local macOS TTS."""
        if not text:
            return
        event = cancel_event if cancel_event is not None else self.session_cancel_event
        res = self.tts.speak(text, cancel_event=event)
        if not res.get("success") and not res.get("cancelled"):
            print(f"[EVO TTS WARNING] {res.get('message')}")

    def initialize(self, re_enroll: bool = False):
        """Initialize local models, enrollment, LLM, Whisper, wake-word spotter, and speaker verifier."""
        try:
            print("\n================================")
            print("       INITIALIZING EVO AI")
            print("================================\n")

            print("[0/5] Checking local wake-word & speaker models...")
            ensure_local_models()
            if not ensure_voice_enrollment(force=re_enroll):
                raise RuntimeError("Voice enrollment did not complete.")

            print("\n[1/5] Initializing local AI brain...")
            if self.brain.initialize() is False:
                raise RuntimeError("Local AI brain initialization failed.")
            print("[OK] Local AI brain ready.")

            print("\n[2/5] Warming up local speech recognizer...")
            self.voice_manager.warm_up()
            print("[OK] Speech recognizer warm.")

            print("\n[3/5] Initializing wake-word detector...")
            if self.wake_detector.initialize() is False:
                raise RuntimeError("Wake-word detector initialization failed.")
            print("[OK] Wake-word detector ready.")

            print("\n[4/5] Initializing speaker verification...")
            if self.speaker_verification.initialize() is False:
                raise RuntimeError("Speaker verification initialization failed.")
            print("[OK] Speaker verification ready.")

            print("\n[5/5] User takeover monitor, screen access & TTS prepared.")
            try:
                out_dev = sd.query_devices(kind="output")["name"]
                print(f"[AUDIO] Default output device: {out_dev}")
            except Exception:
                pass

            self.initialized = True

            print("\n================================")
            print("           EVO READY")
            print("================================")
            print("Say: Hey EVO")
            print("Press Ctrl+C to shut down.\n")

            return True

        except Exception as error:
            print(f"\n[EVO INITIALIZATION ERROR] {error}")
            traceback.print_exc()
            self.shutdown()
            return False

    @staticmethod
    def _normalize_phrase(text: str) -> str:
        cleaned = re.sub(r"[^\w\s]", "", text.lower())
        return re.sub(r"\s+", " ", cleaned).strip()

    @classmethod
    def is_stop_command(cls, command: str) -> bool:
        return cls._normalize_phrase(command) in cls.STOP_PHRASES

    @classmethod
    def is_exit_command(cls, command: str) -> bool:
        return cls._normalize_phrase(command) in cls.EXIT_PHRASES

    @classmethod
    def is_screen_command(cls, command: str) -> bool:
        return cls._normalize_phrase(command) in cls.SCREEN_COMMANDS

    def verify_speaker(self):
        """Verify speaker immediately from wake-word audio buffer (with brief mic retry)."""
        print("\n[EVO] Verifying speaker...")
        self._ui_show(state="verifying", subtitle="Verifying your voice...")

        try:
            wake_audio = getattr(self.wake_detector, "last_audio", None)
            wake_rate = getattr(self.wake_detector, "last_sample_rate", 16000)

            if wake_audio is not None and len(wake_audio) > 0:
                res = self.speaker_verification.verify_wake_audio(
                    wake_audio,
                    sample_rate=wake_rate,
                )
                score = res.get("score", 0.0)
                print(
                    f"[EVO] Wake-word speaker score: {score:.4f} "
                    f"(threshold={self.speaker_verification.threshold:.2f})"
                )
                if res.get("verified"):
                    print("[EVO] Speaker verified.")
                    return True

            self._ui_update(state="verifying", subtitle="Speak briefly to verify...")
            result = self.speaker_verification.verify_microphone(
                duration=2.5,
                on_level=lambda lvl: self._ui_update(level=lvl),
                cancel_event=self.shutdown_event,
            )

            verified = (
                result.get("success", result.get("verified", False))
                if isinstance(result, dict)
                else bool(result)
            )

            if not verified:
                print(
                    "[EVO] Speaker verification failed. "
                    "Returning to wake-word mode."
                )
                self._ui_hide()
                return False

            print("[EVO] Speaker verified.")
            return True

        except Exception as error:
            print(f"[EVO] Speaker verification error: {error}")
            self._ui_hide()
            return False

    def start_takeover_monitor(self):
        if self.takeover_monitor is None:
            raise RuntimeError("Takeover monitor is unavailable.")

        self.session_cancel_event.clear()

        started = self.takeover_monitor.start(self.session_cancel_event)

        if started is not True:
            monitor_error = getattr(self.takeover_monitor, "error", None)
            raise RuntimeError(
                "Could not start physical input monitoring. "
                f"{monitor_error or 'Check macOS permissions.'}"
            )

        print("[EVO] Physical input monitoring active.")

    def stop_takeover_monitor(self):
        if self.takeover_monitor is not None:
            try:
                self.takeover_monitor.stop()
            except Exception as error:
                print(f"[EVO] Takeover monitor shutdown error: {error}")

    def user_took_over(self):
        return self.session_cancel_event.is_set()

    def confirm_sensitive_action(self, prompt_text: str) -> bool:
        """Speak prompt and require explicit voice confirmation for sensitive actions."""
        if self.user_took_over() or self.shutdown_event.is_set():
            return False

        print(f"\n[EVO CONFIRM] {prompt_text}")
        self._ui_show(state="confirming", subtitle=prompt_text, level=0.0)
        self.speak(prompt_text)

        if self.user_took_over() or self.shutdown_event.is_set():
            return False

        response = self.voice_manager.listen_until_silence(
            cancel_event=self.session_cancel_event,
            on_level=lambda lvl: self._ui_update(level=lvl),
            max_duration=8.0,
        )

        if self.user_took_over() or not isinstance(response, dict):
            return False

        if not response.get("success"):
            return False

        spoken = self._normalize_phrase(response.get("text", ""))
        print(f"[YOU CONFIRM] {spoken}")
        if not spoken:
            return False

        if spoken in self.CONFIRM_YES_WORDS:
            return True

        tokens = set(spoken.split())
        if tokens & {"yes", "confirm", "proceed", "haan", "ha", "ok", "okay"}:
            return not (tokens & {"no", "not", "cancel", "nahi", "mat", "stop"})

        return False

    def read_screen(self):
        print("\n[EVO] Reading screen...")
        self._ui_update(state="acting", subtitle="Reading screen...", level=0.0)

        try:
            result = self.screen_reader.read_screen()

            if not result.get("success"):
                msg = result.get("message", "Unknown error.")
                print("[EVO] Screen reading failed:", msg)
                if "Screen Recording" in msg:
                    self.speak(
                        "Screen reading failed. Please enable Screen Recording permission in System Settings."
                    )
                else:
                    self.speak("Screen reading failed.")
                return

            items = result.get("items", [])

            if not items:
                print("[EVO] No readable text detected.")
                self.speak("No readable text detected on screen.")
                return

            print("\n========== SCREEN CONTENT ==========\n")
            lines = []
            for item in items:
                text = item.get("text", "").strip()
                if text:
                    print(text)
                    lines.append(text)
            print("\n====================================\n")

            self.speak(f"Screen read. Found {len(lines)} text items.")

        except Exception as error:
            print(f"[EVO SCREEN ERROR] {error}")
            self.speak("Screen reading encountered an error.")

    def execute_command(self, command: str):
        if not command:
            return

        if self.user_took_over() or self.shutdown_event.is_set():
            return

        print(f"\n[YOU] {command}")

        if self.is_exit_command(command):
            print("[EVO] Shutting down as requested.")
            self.speak("Shutting down.", cancel_event=threading.Event())
            self.shutdown()
            return

        if self.is_stop_command(command):
            print("[EVO] Going back to wake-word mode.")
            self.speak("Goodbye.", cancel_event=self.shutdown_event)
            self.session_cancel_event.set()
            return

        if self.is_screen_command(command):
            self.read_screen()
            return

        print("[EVO] Understanding your command...")
        self._ui_update(state="thinking", subtitle=command, level=0.0)

        def handle_step_progress(idx: int, total: int, label: str, status: str):
            short = label if len(label) <= 36 else label[:33] + "..."
            prefix = f"Step {idx}/{total}"
            if status == "running":
                print(f"[EVO STEP {idx}/{total}] {label}")
                self._ui_update(state="acting", subtitle=f"{prefix}: {short}", level=0.0)
            elif status == "failed":
                print(f"[EVO STEP {idx}/{total}] Failed: {label}")

        try:
            result = self.planner.execute(
                command,
                confirm_fn=self.confirm_sensitive_action,
                on_step=handle_step_progress,
            )

            if self.user_took_over():
                trigger = getattr(self.takeover_monitor, "last_trigger", "input")
                print(
                    f"[EVO] Manual user input detected ({trigger}). "
                    "Control returned to you."
                )
                return

            if not isinstance(result, dict):
                msg = "Invalid response from action planner."
                print(f"[EVO] {msg}")
                self.speak(msg)
                return

            if result.get("success"):
                message = result.get("message", "Action completed.")
                self._ui_update(state="acting", subtitle=message, level=0.0)
                print("[EVO]", message)
                self.speak(message)
            else:
                message = result.get(
                    "message",
                    "I couldn't complete that command.",
                )
                self._ui_update(state="acting", subtitle=message, level=0.0)
                print("[EVO]", message)
                if "Screen Recording" in message:
                    self.speak(
                        "Screen access denied. Enable Screen Recording in System Settings."
                    )
                else:
                    self.speak(message)

        except InterruptedError:
            print("[EVO] Command interrupted by manual input.")

        except Exception as error:
            print(f"[EVO COMMAND ERROR] {error}")
            self.speak("Command failed.")

    def active_session(self):
        print("\n================================")
        print("       EVO ACTIVE SESSION")
        print("================================")
        print("Speak naturally.")
        print("Say 'Stop EVO' to return to standby, or 'Shut down EVO' to exit.")
        print("Mouse or keyboard input returns control to you.")
        print("================================\n")

        try:
            self.start_takeover_monitor()
            self._ui_show(state="listening", subtitle="Listening...", level=0.0)
            self.speak("Yes?")

            if self.user_took_over():
                trigger = getattr(self.takeover_monitor, "last_trigger", "input")
                print(f"\n[EVO] Session cancelled during greeting ({trigger}).")
                return

            while (
                not self.shutdown_event.is_set()
                and not self.session_cancel_event.is_set()
            ):
                if self.user_took_over():
                    trigger = getattr(self.takeover_monitor, "last_trigger", "input")
                    print(f"\n[EVO] Manual user input detected ({trigger}).")
                    break

                self._ui_show(state="listening", subtitle="Listening...", level=0.0)

                def handle_voice_state(voice_state: str):
                    if voice_state == "speech_detected":
                        self._ui_update(subtitle="Hearing you...")
                    elif voice_state == "transcribing":
                        self._ui_update(
                            state="thinking",
                            subtitle="Understanding...",
                            level=0.0,
                        )

                recording = self.voice_manager.listen_until_silence(
                    cancel_event=self.session_cancel_event,
                    on_level=lambda lvl: self._ui_update(level=lvl),
                    on_state=handle_voice_state,
                )

                if self.user_took_over():
                    trigger = getattr(self.takeover_monitor, "last_trigger", "input")
                    print(f"\n[EVO] Manual control restored ({trigger}).")
                    break

                if self.shutdown_event.is_set():
                    break

                if not isinstance(recording, dict):
                    continue

                if not recording.get("success"):
                    message = recording.get("message", "Voice recording failed.")
                    print(f"[EVO VOICE] {message}")
                    continue

                command = recording.get("text", "").strip()
                if not command:
                    continue

                if self.user_took_over():
                    break

                self.execute_command(command)

        except KeyboardInterrupt:
            print("\n[EVO] Keyboard interrupt received.")
            self.shutdown_event.set()

        except Exception as error:
            print(f"\n[EVO SESSION ERROR] {error}")
            traceback.print_exc()

        finally:
            self.tts.stop()
            self.session_cancel_event.set()
            self.stop_takeover_monitor()
            self._ui_hide()
            print("\n[EVO] Active session ended.")

    def run(self):
        if not self.initialized:
            print("[EVO] Initialize EVO before starting.")
            return

        try:
            while not self.shutdown_event.is_set():
                self._ui_hide()
                print("\n[EVO] Waiting for 'Hey EVO'...")

                detected = self.wake_detector.wait_for_wake_word(
                    cancel_event=self.shutdown_event
                )

                if not detected or self.shutdown_event.is_set():
                    break

                print("\n[EVO] Wake word detected.")

                if not self.verify_speaker():
                    self._ui_hide()
                    time.sleep(0.5)
                    continue

                self.active_session()

                if not self.shutdown_event.is_set():
                    print("\n[EVO] Returning to wake-word mode.")

        except KeyboardInterrupt:
            print("\n[EVO] Shutdown requested.")

        except Exception as error:
            print(f"\n[EVO RUNTIME ERROR] {error}")
            traceback.print_exc()

        finally:
            self.shutdown()

    def shutdown(self):
        if self.shutdown_event.is_set():
            return

        print("\n[EVO] Shutting down...")

        self.shutdown_event.set()
        self.session_cancel_event.set()
        self.tts.stop()
        self.controller.cancel_timers()
        self._ui_hide()
        self.stop_takeover_monitor()

        try:
            self.wake_detector.close()
        except Exception as error:
            print(f"[EVO] Wake detector shutdown error: {error}")

        if self.overlay is not None:
            self.overlay.stop()

        print("[EVO] Shutdown complete.")


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description=f"{APP_NAME} local macOS voice assistant")
    parser.add_argument("--re-enroll", action="store_true", help="Record fresh voice enrollment samples before starting")
    parser.add_argument("--setup-only", action="store_true", help="Download local models and run voice enrollment without launching")
    parser.add_argument("--version", action="store_true", help="Print EVO AI version and exit")
    args = parser.parse_args(argv)

    if args.version:
        print(f"{APP_NAME} {APP_VERSION}")
        return

    if args.setup_only:
        ensure_local_models()
        ok = ensure_voice_enrollment(force=args.re_enroll)
        if not ok:
            sys.exit(1)
        print("[EVO SETUP] Ready to run EVO AI.")
        return

    overlay = EvoOverlay()
    evo = EVORuntime(overlay=overlay)

    if not evo.initialize(re_enroll=args.re_enroll):
        return

    overlay.run_with_worker(
        worker_fn=evo.run,
        on_interrupt=evo.shutdown,
    )


if __name__ == "__main__":
    main()
