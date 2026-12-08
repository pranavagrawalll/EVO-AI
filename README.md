# EVO AI — Your Personal AI Desktop Assistant

**A local-first, privacy-focused voice assistant for macOS.**

EVO AI is a personal desktop assistant designed to make your Mac easier to control through natural conversation. It combines on-device AI, voice recognition, wake-word detection, speaker verification, screen understanding, and desktop automation.

Instead of relying on cloud-based AI for its core reasoning, EVO AI is built around local models and macOS technologies to keep its AI processing on your device.

**Download EVO AI:** [Latest macOS Release](https://github.com/pranavagrawalll/EVO-AI/releases/latest)

---

## ✨ Features

### 🎙️ Voice Interaction
- Wake-word detection using Sherpa-ONNX.
- Custom wake phrase: **Hey EVO**.
- Speech-to-text using MLX Whisper.
- Natural-language interaction in English and Hinglish.
- Local speaker-verification system.
- Voice responses using text-to-speech.

### 🧠 Local AI Intelligence
- On-device reasoning using Qwen3-8B-4bit.
- MLX and MLX-LM optimized for Apple Silicon.
- Natural-language command understanding.
- Multi-step task planning.
- No cloud AI inference required for the core assistant.

### 🖥️ macOS Automation
- Open and control applications.
- Interact with supported browser workflows.
- Perform keyboard and mouse actions.
- Execute sequential automation tasks.
- Control media playback and volume.
- Work with Apple Notes and Reminders.
- Set and manage timers.

### 👁️ Screen Understanding
- Screen reading using Apple Vision OCR.
- Understand visible text and interface elements.
- Support screen-based interaction and clicking.
- Floating EVO AI status overlay.

### 🛡️ Privacy & Safety
- Local AI inference.
- Local voice processing and speaker verification.
- Sensitive actions require confirmation.
- Physical user input is designed to interrupt automation.
- macOS permissions are respected; EVO does not bypass system security.

---

## 📥 Download & Installation

**Option 1 — Download the macOS application**

Visit the [EVO AI Releases](https://github.com/pranavagrawalll/EVO-AI/releases) page.

Download either:

- `EVO-AI-macOS-arm64.dmg`
- `EVO-AI-macOS-arm64.zip`

For the DMG:

1. Open the downloaded DMG file.
2. Drag `EVO AI.app` into your Applications folder.
3. Right-click the app and select **Open** on the first launch if macOS blocks the unsigned application.
4. Grant the required macOS permissions.
5. Complete the initial setup and voice-enrollment process.

**First-launch requirements:** The app prepares its isolated Python environment and installs the required dependencies. Internet access may be required to download dependencies and AI models. Subsequent AI inference is designed to run locally.

**Option 2 — Install from source**

Requirements:
- Apple Silicon Mac (M1 or newer)
- macOS 14 Sonoma or newer
- Python 3.11+
- Approximately 6 GB of initial free disk space (actual requirements may vary with model downloads)

Clone the repository:

```bash
git clone https://github.com/pranavagrawalll/EVO-AI.git
cd EVO-AI
```

Run the installer:

```bash
chmod +x install.sh
./install.sh
```

The installer prepares the environment, installs dependencies, checks local models and starts EVO AI.

---

## 💬 Example Voice Commands

Some examples of the intended interaction style:

| Category | Example |
|---|---|
| Wake EVO | Hey EVO |
| Applications | Open Brave |
| Websites | Open YouTube |
| Browser | Search for engineering mathematics |
| Screen | Read my screen |
| Media | Pause this video |
| Volume | Set volume to 50 percent |
| Notes | Take a note: Buy a charger |
| Reminders | Remind me to submit my assignment |
| Timers | Set a timer for 5 minutes |
| Standby | Thank you EVO |
| Exit | Shut down EVO |

EVO AI is designed to understand conversational instructions and combine compatible actions into multi-step workflows.

---

## ⚙️ Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Local LLM | Qwen3-8B-4bit |
| AI Inference | MLX, MLX-LM |
| Speech Recognition | MLX Whisper |
| Wake-Word Detection | Sherpa-ONNX |
| Speaker Verification | Sherpa-ONNX |
| Screen Understanding | Apple Vision OCR |
| Audio Processing | SoundDevice, SoundFile, NumPy |
| macOS Integration | PyObjC, Quartz |
| Desktop Automation | PyAutoGUI and macOS automation |

---

## 🏗️ Project Structure

```text
EVO-AI/
│
├── .github/
│   └── workflows/
│
├── data/
│   └── models/
│
├── scripts/
│   └── build_macos_app.sh
│
├── src/
│   ├── app.py
│   ├── main.py
│   ├── automation/
│   ├── brain/
│   ├── core/
│   ├── ui/
│   └── voice/
│
├── tests/
│
├── install.sh
├── Install & Run EVO.command
├── requirements.txt
├── pyproject.toml
└── README.md
```

---

## 🔐 Privacy

EVO AI is designed around a local-first architecture.

- Core AI reasoning runs on the Mac.
- Voice processing and speaker verification are designed to happen locally.
- Personal voice enrollment data should remain on the device.
- No cloud AI service is required for core reasoning.
- Initial installation and model downloads may require an internet connection.
- macOS permissions remain under the user's control.

---

## 🚧 Development Status

EVO AI is actively being developed.

The repository and macOS application are publicly available, but this release is still marked as a pre-release.

Current development priorities include:
- Improving wake-word detection reliability.
- Validating speaker-verification accuracy.
- Testing physical user takeover and automation cancellation.
- Improving end-to-end voice interaction.
- Expanding automation reliability and compatibility.

Some features may behave differently depending on macOS permissions, application versions and system configuration.

---

## 🗺️ Roadmap

- [x] Local AI architecture
- [x] MLX-based local language model integration
- [x] Speech recognition integration
- [x] Wake-word detection integration
- [x] Speaker-verification integration
- [x] macOS automation architecture
- [x] Screen-reading integration
- [x] Initial macOS application packaging
- [ ] Improve wake-word reliability
- [ ] Validate complete voice interaction
- [ ] Improve automation cancellation and safety
- [ ] Expand supported application workflows
- [ ] Windows support
- [ ] Android application
- [ ] Further personalization and memory features

---

## 👨‍💻 Developer

**Pranav Mohan Agrawal**

GitHub: [@pranavagrawalll](https://github.com/pranavagrawalll)

---

## ⚠️ Disclaimer

EVO AI is an independent personal software project under active development. It is provided for experimentation, learning and personal productivity. Features and reliability may change between releases.

Use automation responsibly and review sensitive actions before confirming them.

---

**EVO AI — Your Mac. Your Assistant. Your Control.**
