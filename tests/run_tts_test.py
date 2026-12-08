
from src.voice.text_to_speech import TextToSpeech


def main():

    tts = TextToSpeech()

    print("\nEVO TEXT TO SPEECH TEST")

    result = tts.get_available_voices()

    if result["success"]:
        print("\nAvailable voices:")
        print(", ".join(result["voices"][:30]))

    text = input("\nEnter something for EVO to speak: ")

    if not text.strip():
        print("No text provided.")
        return

    result = tts.speak(text)

    print("\n", result["message"])


if __name__ == "__main__":
    main()
