from pathlib import Path
import tempfile

import mlx_whisper
import numpy as np
import soundfile as sf


class SpeechRecognizer:
    """Fast local speech-to-text using mlx-whisper for English, Roman Hindi, and Hinglish."""

    MODEL = "mlx-community/whisper-small-mlx"
    DEFAULT_PROMPT = (
        "Hey EVO. Stop EVO. Shut down EVO. Open YouTube, Brave Browser, Safari, Chrome, "
        "WhatsApp, Spotify, Notes, Clock, Reminders, Downloads. Click on, pause this video, "
        "play this video, resume video, next video, previous video, fast forward 10 seconds, "
        "rewind 10 seconds, fullscreen, mute volume, unmute, set volume to 50 percent, "
        "increase volume, decrease volume, close this tab, close left tab, close right tab, "
        "switch tab, scroll down, scroll up, set timer, display timer, band karo, kholo."
    )

    def __init__(self):
        self.model = self._resolve_local_model_path(self.MODEL)

    @staticmethod
    def _resolve_local_model_path(repo_id: str) -> str:
        """Use the local HuggingFace cache snapshot directly when available."""
        cache_dir = (
            Path.home()
            / ".cache"
            / "huggingface"
            / "hub"
            / f"models--{repo_id.replace('/', '--')}"
            / "snapshots"
        )
        if cache_dir.is_dir():
            snapshots = sorted(
                (p for p in cache_dir.iterdir() if p.is_dir()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if snapshots:
                return str(snapshots[0])
        return repo_id

    def warm_up(self):
        """Pre-load mlx-whisper weights into memory so the first command is fast."""
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
            sf.write(tmp.name, np.zeros(1600, dtype=np.float32), 16000)
            self._run_whisper(Path(tmp.name), language="en")

    def _run_whisper(self, audio_file: Path, language="en"):
        kwargs = {
            "path_or_hf_repo": self.model,
            "task": "transcribe",
            "temperature": 0.0,
            "verbose": False,
            "initial_prompt": self.DEFAULT_PROMPT,
        }
        if language:
            kwargs["language"] = language

        return mlx_whisper.transcribe(str(audio_file), **kwargs)

    def transcribe(self, audio_path, language="en"):
        """Transcribe an audio file locally in a single fast pass."""
        audio_file = Path(audio_path).expanduser().resolve()

        if not audio_file.is_file():
            return {
                "success": False,
                "message": "Audio recording file nahi mili.",
            }

        try:
            result = self._run_whisper(audio_file, language=language)
            text = result.get("text", "").strip()
            detected_language = result.get("language") or language or "en"

            if not text:
                return {
                    "success": False,
                    "message": "Voice mein clear speech detect nahi hui.",
                }

            return {
                "success": True,
                "text": text,
                "language": detected_language,
                "message": "Voice successfully converted to text.",
            }

        except Exception as error:
            return {
                "success": False,
                "message": f"Speech recognition failed: {error}",
            }
