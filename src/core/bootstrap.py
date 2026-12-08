"""First-run model bootstrapper and voice enrollment checks for standalone installs."""

from pathlib import Path
import shutil
import tarfile
import urllib.request

from src.core.paths import get_data_dir, resolve_model_dir, resolve_model_file


KWS_DIR_NAME = "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
KWS_ARCHIVE_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "kws-models/sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20.tar.bz2"
)
SPEAKER_MODEL_REL = Path("speaker_verification") / "speaker_model.onnx"
SPEAKER_MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "speaker-recongition-models/nemo_en_titanet_small.onnx"
)

DEFAULT_KEYWORDS_TXT = "\n".join(
    [
        "HH EY1 IY1 V OW0 @HEY_EVO",
        "HH EY1 V OW0 @HEY_EVO",
        "HH IY1 V OW0 @HEY_EVO",
        "HH IY1 W OW0 @HEY_EVO",
        "HH EY1 W OW0 @HEY_EVO",
        "HH IY1 W AO1 @HEY_EVO",
        "HH EY1 IY0 V OW0 @HEY_EVO",
        "HH EY1 V AH0 @HEY_EVO",
        "HH IY1 V AH0 @HEY_EVO",
    ]
) + "\n"

REQUIRED_KWS_FILES = (
    "tokens.txt",
    "encoder-epoch-13-avg-2-chunk-16-left-64.onnx",
    "decoder-epoch-13-avg-2-chunk-16-left-64.onnx",
    "joiner-epoch-13-avg-2-chunk-16-left-64.onnx",
)


def _download_file(url: str, dest: Path, label: str):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    print(f"[EVO SETUP] Downloading {label}...")

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "EVO-AI-Setup/1.0"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp_path, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        last_pct = -10
        while True:
            chunk = resp.read(1024 * 128)
            if not chunk:
                break
            out.write(chunk)
            downloaded += len(chunk)
            if total > 0:
                pct = int(downloaded * 100 / total)
                if pct >= last_pct + 10 or pct == 100:
                    last_pct = pct
                    mb_done = downloaded / (1024 * 1024)
                    mb_tot = total / (1024 * 1024)
                    print(f"  -> {pct}% ({mb_done:.1f} / {mb_tot:.1f} MB)")

    shutil.move(str(tmp_path), str(dest))


def ensure_local_models() -> Path:
    """Ensure wake-word KWS, keywords.txt, and speaker verification ONNX models exist locally."""
    models_root = get_data_dir() / "models"
    models_root.mkdir(parents=True, exist_ok=True)

    keywords_file = resolve_model_file("keywords.txt")
    if not keywords_file.is_file():
        target_kw = models_root / "keywords.txt"
        target_kw.write_text(DEFAULT_KEYWORDS_TXT, encoding="utf-8")
        print(f"[EVO SETUP] Created wake-word keywords file at {target_kw}")

    kws_dir = resolve_model_dir(KWS_DIR_NAME)
    missing_kws = [f for f in REQUIRED_KWS_FILES if not (kws_dir / f).is_file()]
    if missing_kws:
        archive_path = models_root / f"{KWS_DIR_NAME}.tar.bz2"
        _download_file(KWS_ARCHIVE_URL, archive_path, "wake-word ONNX model (~31 MB)")
        print("[EVO SETUP] Extracting wake-word model archive...")
        with tarfile.open(archive_path, "r:bz2") as tar:
            tar.extractall(path=models_root)
        try:
            archive_path.unlink()
        except OSError:
            pass

    speaker_file = resolve_model_file(SPEAKER_MODEL_REL)
    if not speaker_file.is_file():
        target_spk = models_root / SPEAKER_MODEL_REL
        _download_file(SPEAKER_MODEL_URL, target_spk, "speaker verification model (~38 MB)")

    return models_root


def count_enrollment_samples() -> int:
    enroll_root = get_data_dir() / "voice" / "evo_enrollment"
    if not enroll_root.is_dir():
        return 0
    return len(list(enroll_root.glob("session_*/*.wav")))


def ensure_voice_enrollment(force: bool = False) -> bool:
    """Run interactive first-time voice enrollment if fewer than 3 samples exist."""
    if not force and count_enrollment_samples() >= 3:
        return True

    from src.voice.voice_enrollment import VoiceEnrollment

    print("\n====================================")
    print("   FIRST-TIME VOICE SETUP FOR EVO")
    print("====================================")
    print("EVO verifies your voice locally before running commands.")
    print("Let's record 6 short 'Hey EVO' samples (~25 seconds total).\n")

    enrollment = VoiceEnrollment(total_samples=6, min_samples=3)
    return bool(enrollment.start_enrollment())
