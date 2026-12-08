
from src.voice.voice_manager import VoiceManager


def main():

    print("\n================================")
    print("       EVO VOICE SYSTEM")
    print("================================")

    try:
        voice = VoiceManager()

        info = voice.get_microphone_info()

        if not info.get("success"):
            print("\nMicrophone error:", info.get("message"))
            return

        print("\nMicrophone:", info["name"])
        print("Sample rate:", info["sample_rate"])

        while True:

            command = input(
                "\nPress ENTER to speak or type 'exit': "
            ).strip()

            if command.lower() in ("exit", "quit"):
                print("\nVoice system stopped.")
                break

            result = voice.listen_once()

            if not result.get("success"):
                print("\nEVO:", result.get("message"))
                continue

            print("\n========== RECOGNIZED VOICE ==========")
            print("Text:", result["text"])
            print("Language:", result.get("language"))
            print("Duration:", result.get("duration"), "seconds")
            print("Audio:", result.get("audio_path"))
            print("======================================")

    except Exception as error:
        print("\nVoice system initialization failed:")
        print(error)


if __name__ == "__main__":
    main()
