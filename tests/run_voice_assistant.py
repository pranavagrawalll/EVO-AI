
import re

from src.brain.local_brain import LocalBrain
from src.automation.mac_controller import MacController
from src.automation.screen_reader import ScreenReader
from src.automation.action_planner import ActionPlanner
from src.voice.voice_manager import VoiceManager


def clean_command(text):

    text = re.sub(
        r"^\s*hey\s+evo[\s,!.:-]*",
        "",
        text,
        flags=re.IGNORECASE
    )

    return text.strip()


def main():

    print("\n====================================")
    print("       EVO AI - VOICE MODE")
    print("====================================")

    try:
        print("\nInitializing components...")

        # Initialize Mac controller.
        controller = MacController()

        # Initialize screen reader.
        screen_reader = ScreenReader(controller)

        # Initialize local AI brain.
        brain = LocalBrain()

        # IMPORTANT: Load the model and tokenizer.
        brain.initialize()

        # Initialize action planner only after brain initialization.
        planner = ActionPlanner(
            brain,
            controller,
            screen_reader
        )

        # Initialize voice system.
        voice = VoiceManager()

        print("\nEVO Voice Assistant is ready!")
        print("\nPress ENTER and speak your command.")
        print("Type 'exit' to close.")

    except Exception as error:
        print("\nInitialization failed:")
        print(error)
        return

    while True:

        try:
            command = input(
                "\nReady for voice command: "
            ).strip()

            if command.lower() in ("exit", "quit"):
                print("\nEVO Voice Assistant stopped.")
                break

            result = voice.listen_once()

            if not result.get("success"):
                print(
                    "\nVoice error:",
                    result.get("message")
                )
                continue

            recognized_text = result.get("text", "")
            user_command = clean_command(recognized_text)

            if not user_command:
                print("\nNo command detected.")
                continue

            print("\nRecognized command:", user_command)

            print("\nEVO is processing your command...")

            action_result = planner.execute(user_command)

            if isinstance(action_result, dict):

                if action_result.get("success"):
                    print("\nAction completed successfully.")

                else:
                    print(
                        "\nAction failed:",
                        action_result.get(
                            "message",
                            "Unknown error."
                        )
                    )

            else:
                print("\nEVO:", action_result)

        except KeyboardInterrupt:
            print("\n\nEVO stopped.")
            break

        except Exception as error:
            print("\nUnexpected error:")
            print(error)


if __name__ == "__main__":
    main()
