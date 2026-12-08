import shutil
import subprocess
import threading
import time


class TextToSpeech:
    """Local macOS speech synthesis using the built-in `say` command."""

    def __init__(self, voice=None, rate=205):
        self.voice = voice
        self.rate = rate

        if not shutil.which("say"):
            raise RuntimeError("macOS say command is not available.")

        if not isinstance(rate, int) or not 100 <= rate <= 300:
            raise ValueError("Speech rate must be between 100 and 300.")

    def get_available_voices(self):
        """Return the list of installed macOS system voices."""
        try:
            result = subprocess.run(
                ["say", "-v", "?"],
                capture_output=True,
                text=True,
                check=True,
            )

            voices = []
            for line in result.stdout.splitlines():
                parts = line.split()
                if parts:
                    voices.append(parts[0])

            return {"success": True, "voices": voices}

        except Exception as error:
            return {"success": False, "message": str(error)}

    def speak(self, text, cancel_event: threading.Event | None = None):
        """Speak text synchronously via macOS `say`, aborting on cancel_event."""
        if not isinstance(text, str) or not text.strip():
            return {"success": False, "message": "Nothing to speak."}

        if cancel_event is not None and cancel_event.is_set():
            return {"success": False, "cancelled": True, "message": "Speech cancelled."}

        command = ["say", "-r", str(self.rate)]
        if self.voice:
            command.extend(["-v", self.voice])
        command.append(text.strip())

        try:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )

            while proc.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    return {
                        "success": False,
                        "cancelled": True,
                        "message": "Speech cancelled.",
                    }
                time.sleep(0.05)

            if proc.returncode != 0:
                stderr = (proc.stderr.read() if proc.stderr else "").strip()
                return {
                    "success": False,
                    "message": stderr or f"say exited with {proc.returncode}",
                }

            return {"success": True, "message": "Speech completed."}

        except Exception as error:
            return {"success": False, "message": str(error)}

    def stop(self):
        """Stop any running `say` process."""
        try:
            subprocess.run(["killall", "say"], capture_output=True, text=True)
            return {"success": True, "message": "Speech stopped."}
        except Exception as error:
            return {"success": False, "message": str(error)}
