"""EVO AI voice manager.

Records speech until silence is detected and transcribes locally
using the existing SpeechRecognizer.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np
import sounddevice as sd
import soundfile as sf

from src.core.paths import get_data_dir
from src.voice.speech_recognition import SpeechRecognizer


class VoiceManager:
    """Capture voice commands from the active microphone and transcribe locally."""

    SAMPLE_RATE = 16000
    CHANNELS = 1

    BLOCK_DURATION = 0.08
    SILENCE_DURATION = 0.60

    MAX_RECORDING_DURATION = 15.0
    MIN_SPEECH_DURATION = 0.25

    RMS_THRESHOLD = 0.008

    def __init__(self):
        self.recognizer = SpeechRecognizer()

        self.output_dir = (
            get_data_dir()
            / "voice"
            / "commands"
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._cached_input_rate = None

    def warm_up(self):
        """Warm up local speech recognition and cache input device sample rate."""
        self._resolve_input_sample_rate()
        self.recognizer.warm_up()

    def _resolve_input_sample_rate(self):
        """Resolve the default input device's native sample rate with 16k fallback."""
        if self._cached_input_rate is not None:
            return self._cached_input_rate

        candidate_rates = []
        try:
            device = sd.query_devices(kind="input")
            native_rate = int(round(float(device.get("default_samplerate", 0))))
            if native_rate > 0:
                candidate_rates.append(native_rate)
        except Exception:
            pass

        if self.SAMPLE_RATE not in candidate_rates:
            candidate_rates.append(self.SAMPLE_RATE)

        for rate in candidate_rates:
            try:
                sd.check_input_settings(
                    channels=self.CHANNELS,
                    dtype="float32",
                    samplerate=rate,
                )
                self._cached_input_rate = rate
                return rate
            except Exception:
                continue

        self._cached_input_rate = self.SAMPLE_RATE
        return self.SAMPLE_RATE

    def listen_until_silence(
        self,
        cancel_event: threading.Event | None = None,
        on_level: Callable[[float], None] | None = None,
        on_state: Callable[[str], None] | None = None,
        max_duration: float | None = None,
    ):
        """Record speech until trailing silence, then transcribe locally."""
        print("\nEVO is listening...")

        input_rate = self._resolve_input_sample_rate()
        block_size = max(1, int(round(input_rate * self.BLOCK_DURATION)))
        recording_limit = float(max_duration or self.MAX_RECORDING_DURATION)

        pre_roll = deque(maxlen=5)
        audio_chunks = []
        speaking = False
        speech_duration = 0.0
        silence_duration = 0.0
        started_at = time.monotonic()

        try:
            with sd.InputStream(
                samplerate=input_rate,
                channels=self.CHANNELS,
                dtype="float32",
                blocksize=block_size,
            ) as stream:
                while time.monotonic() - started_at < recording_limit:
                    if cancel_event is not None and cancel_event.is_set():
                        return {
                            "success": False,
                            "cancelled": True,
                            "message": "Listening cancelled.",
                        }

                    audio, _ = stream.read(block_size)
                    frame = np.ascontiguousarray(audio, dtype=np.float32).reshape(-1)
                    rms = float(np.sqrt(np.mean(np.square(frame)) + 1e-12))

                    if on_level is not None:
                        try:
                            on_level(min(1.0, rms * 14.0))
                        except Exception:
                            pass

                    frame_duration = len(frame) / input_rate

                    if not speaking:
                        pre_roll.append(frame.copy())
                        if rms >= self.RMS_THRESHOLD:
                            speaking = True
                            audio_chunks.extend(list(pre_roll))
                            speech_duration += frame_duration
                            if on_state is not None:
                                try:
                                    on_state("speech_detected")
                                except Exception:
                                    pass
                    else:
                        audio_chunks.append(frame.copy())
                        if rms >= self.RMS_THRESHOLD:
                            speech_duration += frame_duration
                            silence_duration = 0.0
                        else:
                            silence_duration += frame_duration
                            if silence_duration >= self.SILENCE_DURATION:
                                break

            if not speaking:
                return {
                    "success": False,
                    "message": "I didn't hear anything. Please try again.",
                }

            if speech_duration < self.MIN_SPEECH_DURATION:
                return {
                    "success": False,
                    "message": "The recording was too short. Please try again.",
                }

            audio_data = np.concatenate(audio_chunks).astype(np.float32)
            filename = f"evo_command_{int(time.time() * 1000)}.wav"
            audio_path = self.output_dir / filename

            sf.write(str(audio_path), audio_data, input_rate)

            if cancel_event is not None and cancel_event.is_set():
                return {
                    "success": False,
                    "cancelled": True,
                    "message": "Session cancelled.",
                }

            if on_state is not None:
                try:
                    on_state("transcribing")
                except Exception:
                    pass

            print("\nProcessing your voice locally...")

            transcription = self.recognizer.transcribe(str(audio_path))
            if not transcription.get("success"):
                return transcription

            recognized_text = transcription.get("text", "").strip()
            if not recognized_text:
                return {
                    "success": False,
                    "message": (
                        "Speech was recorded but no clear words were recognized."
                    ),
                }

            return {
                "success": True,
                "text": recognized_text,
                "language": transcription.get("language"),
                "audio_path": str(audio_path),
                "duration": len(audio_data) / input_rate,
                "message": "Voice command recognized successfully.",
            }

        except Exception as error:
            return {
                "success": False,
                "message": f"Microphone/recording error: {error}",
            }

    def listen_once(self):
        return self.listen_until_silence()

    def get_microphone_info(self):
        try:
            return sd.query_devices(kind="input")
        except Exception as error:
            return {"error": str(error)}
