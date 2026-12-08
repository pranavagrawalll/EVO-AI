from pathlib import Path
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.brain.local_brain import LocalBrain


def type_response(text, delay=0.012):
    """Display the response character by character."""

    for character in text:
        print(character, end="", flush=True)
        time.sleep(delay)

    print()


def main():

    print("\n===================================")
    print("             EVO AI")
    print("===================================")

    assistant = LocalBrain()

    try:
        print("\nInitializing EVO AI...")
        assistant.initialize()

        print("\nEVO AI is ready!")
        print("Type 'exit' to close.\n")

        while True:

            try:
                user_input = input("You: ").strip()

                if not user_input:
                    continue

                if user_input.lower() in ["exit", "quit", "bye"]:
                    print("\nEVO AI shutting down...")
                    break

                print("\nEVO: ", end="", flush=True)

                response = assistant.stream_think(user_input)

                type_response(response)

                print()

            except KeyboardInterrupt:
                print("\n\nEVO AI shutting down...")
                break

            except Exception as error:
                print("\n\nEVO encountered an error:", error)

    except Exception as error:
        print("\nUnable to initialize EVO AI:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
