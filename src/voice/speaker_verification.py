from pathlib import Path
import time

import numpy as np
import sherpa_onnx
import sounddevice as sd
import soundfile as sf

from src.core.paths import get_data_dir, resolve_model_file


class SpeakerVerification:
    """Verify the active speaker against the enrolled owner voice profile."""

    DEFAULT_THRESHOLD = 0.36

    def __init__(self, threshold=DEFAULT_THRESHOLD):
        self.model_path = resolve_model_file(
            Path("speaker_verification") / "speaker_model.onnx"
        )

        self.enrollment_dir = (
            get_data_dir() / "voice" / "evo_enrollment"
        )

        self.threshold = float(threshold)
        self.sample_rate = 16000
        self.extractor = None
        self.manager = None

    def initialize(self):
        """Load the speaker embedding model and enroll all owner samples."""
        if self.manager is not None:
            return True

        self.model_path = resolve_model_file(
            Path("speaker_verification") / "speaker_model.onnx"
        )

        print("\nLoading EVO speaker verification...")

        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"Speaker model not found: {self.model_path}"
            )

        recordings = sorted(
            self.enrollment_dir.glob("session_*/*.wav")
        )

        if len(recordings) < 3:
            raise RuntimeError(
                "At least 3 enrollment recordings are required."
            )

        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(self.model_path),
            num_threads=2,
            debug=False,
            provider="cpu",
        )

        if not config.validate():
            raise RuntimeError("Invalid speaker model configuration.")

        self.extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)

        self.manager = sherpa_onnx.SpeakerEmbeddingManager(
            self.extractor.dim
        )

        embeddings = []

        print(f"Processing {len(recordings)} voice samples...")

        for recording in recordings:
            embedding = self._get_embedding_from_file(recording)
            embeddings.append(embedding)

        reference = np.mean(embeddings, axis=0).astype(np.float32)

        if not self.manager.add("owner", reference):
            raise RuntimeError("Could not register enrolled voice.")

        print("EVO speaker verification is ready!")
        print(f"Registered recordings: {len(recordings)} (threshold={self.threshold:.2f})")
        return True

    def _get_embedding_from_file(self, audio_path):
        audio, sample_rate = sf.read(
            str(audio_path),
            dtype="float32",
            always_2d=True,
        )

        audio = np.ascontiguousarray(audio[:, 0])
        return self._get_embedding(audio, sample_rate=sample_rate)

    def _get_embedding(self, audio, sample_rate=None):
        rate = int(sample_rate or self.sample_rate)
        stream = self.extractor.create_stream()

        stream.accept_waveform(
            sample_rate=rate,
            waveform=np.ascontiguousarray(audio, dtype=np.float32),
        )

        stream.input_finished()

        if not self.extractor.is_ready(stream):
            raise RuntimeError(
                "Audio is too short for speaker verification."
            )

        return np.asarray(
            self.extractor.compute(stream),
            dtype=np.float32,
        )

    def _resolve_input_sample_rate(self):
        """Resolve the default input device's native sample rate with 16k fallback."""
        candidate_rates = []
        try:
            device = sd.query_devices(kind="input")
            native_rate = int(round(float(device.get("default_samplerate", 0))))
            if native_rate > 0:
                candidate_rates.append(native_rate)
        except Exception:
            pass

        if self.sample_rate not in candidate_rates:
            candidate_rates.append(self.sample_rate)

        for rate in candidate_rates:
            try:
                sd.check_input_settings(
                    channels=1,
                    dtype="float32",
                    samplerate=rate,
                )
                return rate
            except Exception:
                continue

        return self.sample_rate

    @staticmethod
    def _extract_active_speech(audio, rate, rms_min=0.004):
        """Trim leading/trailing silence around active speech frames."""
        step = max(1, int(rate * 0.05))
        frames = [audio[i : i + step] for i in range(0, len(audio), step)]
        active_idx = [
            i for i, f in enumerate(frames)
            if float(np.sqrt(np.mean(np.square(f)) + 1e-12)) >= rms_min
        ]
        if not active_idx:
            return audio
        lo = max(0, active_idx[0] - 4)
        hi = min(len(frames), active_idx[-1] + 5)
        return np.concatenate(frames[lo:hi])

    def verify_audio(self, audio, sample_rate=None):
        """Verify an in-memory 1-D audio buffer against the enrolled owner."""
        if self.manager is None:
            raise RuntimeError("Initialize verification first.")

        samples = np.ascontiguousarray(audio, dtype=np.float32).reshape(-1)
        if samples.size == 0 or np.max(np.abs(samples)) < 0.004:
            return {"verified": False, "score": 0.0, "reason": "No clear voice detected."}

        embedding = self._get_embedding(samples, sample_rate=sample_rate)
        score = float(self.manager.score("owner", embedding))
        matched_name = self.manager.search(
            embedding,
            threshold=self.threshold,
        )

        return {
            "verified": matched_name == "owner",
            "score": score,
            "reason": "Voice verified." if matched_name == "owner" else "Voice did not match owner.",
        }

    def verify_wake_audio(self, audio, sample_rate=None):
        """Verify the rolling wake-word buffer using full clip, active speech, and 1.4s tail."""
        rate = int(sample_rate or self.sample_rate)
        samples = np.ascontiguousarray(audio, dtype=np.float32).reshape(-1)

        candidates = [samples]
        tail_len = int(round(1.4 * rate))
        if samples.size > tail_len:
            candidates.append(samples[-tail_len:])

        active = self._extract_active_speech(samples, rate)
        if active.size >= int(0.45 * rate) and active.size < samples.size:
            candidates.append(active)

        best_res = {"verified": False, "score": 0.0, "reason": "No clear voice detected."}
        for clip in candidates:
            try:
                res = self.verify_audio(clip, sample_rate=rate)
            except RuntimeError:
                continue
            if res["score"] > best_res["score"]:
                best_res = res
            if best_res["verified"]:
                break
        return best_res

    def verify_microphone(self, duration=2.5, on_level=None, cancel_event=None):
        """Capture short speech from the microphone and verify the speaker."""
        if self.manager is None:
            raise RuntimeError("Initialize verification first.")

        # Allow previous PortAudio stream (e.g. WakeWordDetector) to release cleanly.
        time.sleep(0.08)

        input_rate = self._resolve_input_sample_rate()
        block_duration = 0.1
        block_size = max(1, int(round(input_rate * block_duration)))
        rms_threshold = 0.007
        min_speech_seconds = 0.7
        trailing_silence_seconds = 0.55

        chunks = []
        speaking = False
        speech_seconds = 0.0
        silence_seconds = 0.0
        started_at = time.monotonic()

        print(f"\nSpeak briefly to verify voice (up to {duration}s)...")

        with sd.InputStream(
            samplerate=input_rate,
            channels=1,
            dtype="float32",
            blocksize=block_size,
        ) as stream:
            while time.monotonic() - started_at < duration:
                if cancel_event is not None and cancel_event.is_set():
                    return False

                samples, _ = stream.read(block_size)
                frame = np.ascontiguousarray(samples, dtype=np.float32).reshape(-1)
                rms = float(np.sqrt(np.mean(np.square(frame)) + 1e-12))

                if on_level is not None:
                    try:
                        on_level(min(1.0, rms * 14.0))
                    except Exception:
                        pass

                chunks.append(frame.copy())
                frame_sec = frame.size / input_rate

                if rms >= rms_threshold:
                    speaking = True
                    speech_seconds += frame_sec
                    silence_seconds = 0.0
                elif speaking:
                    silence_seconds += frame_sec
                    if (
                        speech_seconds >= min_speech_seconds
                        and silence_seconds >= trailing_silence_seconds
                    ):
                        break

        if not chunks or not speaking:
            print("No clear voice detected.")
            return False

        audio = np.concatenate(chunks)
        result = self.verify_wake_audio(audio, sample_rate=input_rate)
        score = result["score"]
        print(f"Speaker similarity score: {score:.4f} (threshold={self.threshold:.2f})")

        if result["verified"]:
            print("\nVoice verified: This matches the enrolled voice.")
            return True

        print("\nVoice not verified.")
        return False


if __name__ == "__main__":
    verifier = SpeakerVerification()
    verifier.initialize()
    verifier.verify_microphone()
