
from pathlib import Path
from datetime import datetime
import json
import wave

import numpy as np
import sounddevice as sd

from src.core.paths import get_data_dir


class VoiceEnrollment:

    SAMPLE_RATE = 16000
    CHANNELS = 1
    RECORD_SECONDS = 4
    TOTAL_SAMPLES = 12

    def __init__(self, total_samples: int = TOTAL_SAMPLES, min_samples: int = 8):
        self.TOTAL_SAMPLES = int(total_samples)
        self.MIN_SAMPLES = int(min_samples)

        self.enrollment_root = (
            get_data_dir() / "voice" / "evo_enrollment"
        )

        self.enrollment_root.mkdir(
            parents=True,
            exist_ok=True
        )

        self.session_dir = (
            self.enrollment_root
            / datetime.now().strftime("session_%Y%m%d_%H%M%S")
        )

        self.session_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        self.phrase = "Hey EVO"

    def get_microphone(self):
        """Display the default recording device."""

        device = sd.query_devices(kind="input")

        print("\nSelected microphone:")
        print(device["name"])

        return device

    def record_sample(self, sample_number):
        """Record one wake phrase sample."""

        print("\n" + "-" * 45)
        print(f"VOICE SAMPLE {sample_number}/{self.TOTAL_SAMPLES}")
        print("-" * 45)

        input(
            "Press ENTER when ready to record..."
        )

        print("\nRecording now!")
        print(f"Say '{self.phrase}' naturally.")

        audio = sd.rec(
            int(self.RECORD_SECONDS * self.SAMPLE_RATE),
            samplerate=self.SAMPLE_RATE,
            channels=self.CHANNELS,
            dtype="float32"
        )

        sd.wait()

        audio = np.asarray(
            audio,
            dtype=np.float32
        ).reshape(-1)

        peak = float(np.max(np.abs(audio)))
        rms = float(np.sqrt(np.mean(audio ** 2)))

        print(f"\nPeak: {peak:.4f}")
        print(f"RMS: {rms:.4f}")

        if rms < 0.005:
            print("Recording too quiet. Please repeat this sample.")
            return False

        filename = f"sample_{sample_number:02d}.wav"

        filepath = self.session_dir / filename

        # Convert float audio into 16-bit PCM.
        audio = np.clip(audio, -1.0, 1.0)
        pcm_audio = (audio * 32767).astype(np.int16)

        with wave.open(str(filepath), "wb") as wav_file:
            wav_file.setnchannels(self.CHANNELS)
            wav_file.setsampwidth(2)
            wav_file.setframerate(self.SAMPLE_RATE)
            wav_file.writeframes(pcm_audio.tobytes())

        print(f"Saved: {filename}")

        return True

    def start_enrollment(self):
        """Collect voice samples for EVO."""

        print("\n====================================")
        print("       EVO VOICE ENROLLMENT")
        print("====================================")

        print("\nThis process records your voice locally.")
        print("No audio is uploaded to a cloud server.")

        print("\nInstructions:")
        print("1. Sit comfortably near your MacBook.")
        print("2. Speak in your normal voice.")
        print("3. Say the complete wake phrase once per recording.")
        print("4. Keep your distance from the microphone consistent.")
        print("5. Do not shout or deliberately imitate another voice.")

        print("\nWake phrase:", self.phrase)
        print("Total recordings:", self.TOTAL_SAMPLES)
        print("Duration per recording:", self.RECORD_SECONDS, "seconds")

        try:
            self.get_microphone()

            input("\nPress ENTER to begin enrollment...")

            successful_samples = 0

            for number in range(1, self.TOTAL_SAMPLES + 1):

                success = self.record_sample(number)

                if success:
                    successful_samples += 1

            metadata = {
                "assistant_name": "EVO",
                "wake_phrase": self.phrase,
                "sample_rate": self.SAMPLE_RATE,
                "channels": self.CHANNELS,
                "recording_duration_seconds": self.RECORD_SECONDS,
                "successful_samples": successful_samples,
                "total_samples": self.TOTAL_SAMPLES,
                "created_at": datetime.now().isoformat(),
            }

            metadata_path = self.session_dir / "metadata.json"

            with open(metadata_path, "w", encoding="utf-8") as file:
                json.dump(metadata, file, indent=4)

            print("\n====================================")
            print("       ENROLLMENT FINISHED")
            print("====================================")

            print(f"\nSuccessful recordings: {successful_samples}")
            print(f"Saved locally in:\n{self.session_dir}")

            if successful_samples < self.MIN_SAMPLES:
                print(
                    "\nNot enough good recordings. "
                    "Please repeat the enrollment."
                )
                return False

            print("\nVoice samples are ready for the next phase.")
            return True

        except KeyboardInterrupt:
            print("\nEnrollment cancelled by user.")
            return False

        except Exception as error:
            print(f"\nEnrollment error: {error}")
            return False


if __name__ == "__main__":
    enrollment = VoiceEnrollment()
    enrollment.start_enrollment()
