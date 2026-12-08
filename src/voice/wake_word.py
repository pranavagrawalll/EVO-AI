from collections import deque
from pathlib import Path
import threading

import numpy as np
import sherpa_onnx
import sounddevice as sd

from src.core.paths import resolve_model_dir, resolve_model_file


class WakeWordDetector:
    """Local Sherpa-ONNX wake-word detector for 'Hey EVO'."""

    SAMPLE_RATE = 16000
    CHANNELS = 1
    CHUNK_DURATION = 0.1
    DIAGNOSTIC_INTERVAL = 2
    BUFFER_SECONDS = 2.6

    def __init__(self):
        self.model_dir = resolve_model_dir(
            "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
        )

        self.tokens = self.model_dir / "tokens.txt"

        # Use matching FP32 model files.
        self.encoder = (
            self.model_dir
            / "encoder-epoch-13-avg-2-chunk-16-left-64.onnx"
        )

        self.decoder = (
            self.model_dir
            / "decoder-epoch-13-avg-2-chunk-16-left-64.onnx"
        )

        self.joiner = (
            self.model_dir
            / "joiner-epoch-13-avg-2-chunk-16-left-64.onnx"
        )

        self.keywords_file = resolve_model_file("keywords.txt")

        self.keyword_spotter = None
        self.stream = None
        self.last_audio = None
        self.last_sample_rate = self.SAMPLE_RATE

    def refresh_paths(self):
        self.model_dir = resolve_model_dir(
            "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
        )
        self.tokens = self.model_dir / "tokens.txt"
        self.encoder = self.model_dir / "encoder-epoch-13-avg-2-chunk-16-left-64.onnx"
        self.decoder = self.model_dir / "decoder-epoch-13-avg-2-chunk-16-left-64.onnx"
        self.joiner = self.model_dir / "joiner-epoch-13-avg-2-chunk-16-left-64.onnx"
        self.keywords_file = resolve_model_file("keywords.txt")

    def _validate_files(self):
        files = [
            self.tokens,
            self.encoder,
            self.decoder,
            self.joiner,
            self.keywords_file,
        ]

        missing = [str(f) for f in files if not f.is_file()]

        if missing:
            raise FileNotFoundError(
                "Missing wake-word files:\n" + "\n".join(missing)
            )

    def initialize(self):
        """Load the Sherpa-ONNX keyword spotter and initialize its stream."""
        if self.keyword_spotter is not None:
            return True

        self.refresh_paths()
        self._validate_files()

        print("\nLoading EVO AI wake-word model...")

        self.keyword_spotter = sherpa_onnx.KeywordSpotter(
            tokens=str(self.tokens),
            encoder=str(self.encoder),
            decoder=str(self.decoder),
            joiner=str(self.joiner),
            keywords_file=str(self.keywords_file),
            num_threads=2,
            sample_rate=self.SAMPLE_RATE,
            feature_dim=80,
            max_active_paths=8,
            keywords_score=1.5,
            keywords_threshold=0.08,
            num_trailing_blanks=1,
            provider="cpu",
        )

        self.stream = self.keyword_spotter.create_stream()

        print("Wake-word model loaded successfully!")
        return True

    def _resolve_input_settings(self):
        """Determine the active input device name and native sample rate."""
        device_name = "default input"
        candidate_rates = []

        try:
            device = sd.query_devices(kind="input")
            device_name = device.get("name", device_name)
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
                return device_name, rate
            except Exception:
                continue

        return device_name, self.SAMPLE_RATE

    def process_audio_chunk(self, samples, sample_rate=None):
        """Feed one audio chunk into the spotter and return any detected keyword."""
        if self.keyword_spotter is None:
            self.initialize()
        if self.stream is None:
            self.stream = self.keyword_spotter.create_stream()

        rate = int(sample_rate or self.SAMPLE_RATE)
        audio = np.ascontiguousarray(samples, dtype=np.float32).reshape(-1)
        if audio.size == 0:
            return ""

        self.stream.accept_waveform(rate, audio)

        while self.keyword_spotter.is_ready(self.stream):
            self.keyword_spotter.decode_stream(self.stream)

        result = self.keyword_spotter.get_result(self.stream)
        if result:
            self.reset()
        return result

    def wait_for_wake_word(self, cancel_event: threading.Event | None = None):
        """Block on the microphone stream until 'Hey EVO' is detected or cancelled."""
        if cancel_event is not None and cancel_event.is_set():
            return False

        if self.keyword_spotter is None:
            self.initialize()

        self.reset()
        self.last_audio = None

        device_name, input_sample_rate = self._resolve_input_settings()
        block_size = max(1, int(round(input_sample_rate * self.CHUNK_DURATION)))
        diagnostic_chunks = max(
            1, int(round(self.DIAGNOSTIC_INTERVAL / self.CHUNK_DURATION))
        )
        max_ring_chunks = max(
            1, int(round(self.BUFFER_SECONDS / self.CHUNK_DURATION))
        )
        ring_buffer = deque(maxlen=max_ring_chunks)

        count = 0
        window_peak = 0.0
        window_sum_sq = 0.0
        window_samples = 0

        print(
            f"\nListening for 'Hey EVO' on '{device_name}' "
            f"({input_sample_rate} Hz)..."
        )
        print("Say the phrase clearly. Press Ctrl+C to stop.")

        try:
            with sd.InputStream(
                samplerate=input_sample_rate,
                channels=self.CHANNELS,
                dtype="float32",
                blocksize=block_size,
            ) as microphone:

                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        return False

                    samples, overflowed = microphone.read(block_size)

                    if cancel_event is not None and cancel_event.is_set():
                        return False

                    if overflowed:
                        print("Audio overflow warning.")

                    audio = np.ascontiguousarray(
                        samples,
                        dtype=np.float32,
                    ).reshape(-1)
                    ring_buffer.append(audio.copy())

                    result = self.process_audio_chunk(
                        audio,
                        sample_rate=input_sample_rate,
                    )

                    if result:
                        self.last_audio = np.concatenate(list(ring_buffer))
                        self.last_sample_rate = input_sample_rate
                        print("\nWake word detected!")
                        print("Keyword:", result)
                        return True

                    count += 1
                    window_peak = max(window_peak, float(np.max(np.abs(audio))))
                    window_sum_sq += float(np.sum(np.square(audio)))
                    window_samples += audio.size

                    if count >= diagnostic_chunks:
                        rms = float(
                            np.sqrt(window_sum_sq / max(1, window_samples))
                        )
                        print(
                            f"Listening... Peak={window_peak:.4f} "
                            f"| RMS={rms:.4f}",
                            flush=True,
                        )
                        count = 0
                        window_peak = 0.0
                        window_sum_sq = 0.0
                        window_samples = 0

        except KeyboardInterrupt:
            print("\nWake-word listening stopped.")
            return False

        except Exception as error:
            if cancel_event is not None and cancel_event.is_set():
                return False
            print("\nWake-word error:", error)
            return False

    def reset(self):
        """Recreate the Sherpa-ONNX stream so no stale audio/decoder state leaks."""
        if self.keyword_spotter is not None:
            self.stream = self.keyword_spotter.create_stream()

    def close(self):
        """Release stream and model references."""
        self.stream = None
        self.keyword_spotter = None
        self.last_audio = None
