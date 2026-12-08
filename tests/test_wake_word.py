from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.voice.wake_word import WakeWordDetector


def main():
    print("\n========== EVO WAKE WORD TEST ==========")

    detector = WakeWordDetector()

    try:
        print("Initializing EVO wake-word detector...")
        detector.initialize()

        print("\nSay: Hey EVO")
        detected = detector.wait_for_wake_word()

        if detected:
            print("\nSUCCESS: Hey EVO detected!")

    except KeyboardInterrupt:
        print("\nTest stopped by user.")

    except Exception as error:
        print(f"\nTest failed: {error}")

    finally:
        detector.close()


if __name__ == "__main__":
    main()
