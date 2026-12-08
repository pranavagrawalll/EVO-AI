
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import sounddevice as sd

from src.core.paths import get_data_dir


class Microphone:

    def __init__(self, sample_rate=None, channels=1):

        self.channels = channels
        self.audio_data = []

        self.recording_dir = get_data_dir() / "voice"
        self.recording_dir.mkdir(parents=True, exist_ok=True)

        try:
            device = sd.query_devices(kind="input")

            self.sample_rate = (
                int(sample_rate)
                if sample_rate
                else int(device["default_samplerate"])
            )

            if self.sample_rate <= 0:
                raise ValueError("Invalid microphone sample rate.")

        except Exception as error:
            raise RuntimeError(
                f"Microphone initialization failed: {error}"
            ) from error

    def _audio_callback(self, indata, frames, time_info, status):

        if status:
            # Audio warnings are handled without stopping recording.
            pass

        self.audio_data.append(indata.copy())

    def record_until_enter(self):

        self.audio_data = []

        print("\nMicrophone is ready.")
        input("Press ENTER to start recording...")

        print("\nRecording started.")
        print("Speak naturally. Press ENTER again to stop.")

        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                callback=self._audio_callback
            ):
                input()

        except KeyboardInterrupt:
            return {
                "success": False,
                "message": "Recording cancelled."
            }

        except Exception as error:
            return {
                "success": False,
                "message": f"Microphone recording failed: {error}"
            }

        if not self.audio_data:
            return {
                "success": False,
                "message": "No audio was recorded."
            }

        try:
            audio = np.concatenate(self.audio_data, axis=0)

            if audio.size == 0:
                return {
                    "success": False,
                    "message": "Recording is empty."
                }

            # Convert floating-point audio into 16-bit PCM.
            audio = np.clip(audio, -1.0, 1.0)
            audio = (audio * 32767).astype(np.int16)

            filename = (
                "recording_"
                + datetime.now().strftime("%Y%m%d_%H%M%S")
                + ".wav"
            )

            file_path = self.recording_dir / filename

            with wave.open(str(file_path), "wb") as wav_file:
                wav_file.setnchannels(self.channels)
                wav_file.setsampwidth(2)
                wav_file.setframerate(self.sample_rate)
                wav_file.writeframes(audio.tobytes())

            duration = len(audio) / self.sample_rate

            return {
                "success": True,
                "message": "Voice recorded successfully.",
                "path": str(file_path),
                "sample_rate": self.sample_rate,
                "duration": round(duration, 2)
            }

        except Exception as error:
            return {
                "success": False,
                "message": f"Could not save recording: {error}"
            }

    def get_microphone_info(self):

        try:
            device = sd.query_devices(kind="input")

            return {
                "success": True,
                "name": device["name"],
                "sample_rate": self.sample_rate,
                "channels": self.channels
            }

        except Exception as error:
            return {
                "success": False,
                "message": str(error)
            }
