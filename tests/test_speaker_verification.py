from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.voice.speaker_verification import SpeakerVerification


def main():
    verifier = SpeakerVerification()
    verifier.initialize()

    print("\n" + "=" * 45)
    print("EVO VOICE VERIFICATION TEST")
    print("=" * 45)

    result = verifier.verify_microphone(duration=4)

    if result:
        print("\nTEST PASSED")
    else:
        print("\nVOICE NOT MATCHED")


if __name__ == "__main__":
    main()
