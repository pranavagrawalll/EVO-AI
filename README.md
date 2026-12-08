# EVO AI — Local Privacy-First Voice Assistant for macOS

EVO AI is an offline, privacy-first personal macOS assistant built for Apple Silicon (`M1 / M2 / M3 / M4`). Every model runs locally on your Mac:

- **Wake Word (`"Hey EVO"`)**: Sherpa-ONNX streaming keyword spotter
- **Speaker Verification**: Local speaker embedding profile (enrolls your voice on first launch so only you trigger EVO)
- **Speech-to-Text**: `mlx-whisper` (`whisper-small-mlx`, English + Roman Hinglish)
- **Local Reasoning & Planning**: `mlx-lm` (`Qwen3-8B-4bit`) + fast deterministic rules
- **Screen Vision & Clicks**: Apple Vision OCR (`VNRecognizeTextRequest`) + floating `EVO AI` status pill
- **macOS Control**: Any installed `.app`, Brave/Safari/Chrome tabs, same-page search, up to 15-step sequential commands, media/volume controls, Apple Notes, Reminders, Timers, and live keyboard/mouse takeover safety

---

## Requirements

- **Mac**: Apple Silicon (`arm64` — M1, M2, M3, M4 or newer)
- **OS**: macOS 14 Sonoma or newer
- **Python**: Python `3.11+` (`brew install python@3.12` if not already installed)
- **Disk**: ~6 GB free space on first launch (for local Whisper + Qwen3-8B-4bit weights cached in `~/.cache/huggingface`)

---

## Download & Install (For Friends / End Users)

### Option 1: Download the Standalone `.dmg` App (Easiest)
1. Go to the **Releases** page on GitHub and download **`EVO-AI-macOS-arm64.dmg`** (or `EVO-AI-macOS-arm64.zip`).
2. Open the `.dmg` and drag **`EVO AI.app`** into **`Applications`**.
3. **First launch**: Right-click `EVO AI.app` in Applications -> **Open** -> click **Open** (standard macOS step for unsigned open-source apps).
4. Grant macOS permissions when asked (**Microphone**, **Accessibility**, **Screen Recording**, and **Automation** in *System Settings -> Privacy & Security*).
5. On first run, EVO sets up its isolated environment in `~/Library/Application Support/EVO AI`, checks local models, and walks you through recording **6 quick `"Hey EVO"` samples** so it locks onto **your** voice.

### Option 2: Download / Clone from GitHub & Double-Click
```bash
git clone https://github.com/pranavagrawalll/EVO-AI.git evo-ai
cd evo-ai
./install.sh
```
Or simply unzip the GitHub download and double-click **`Install & Run EVO.command`**.

---

## Voice Commands Cheat Sheet

- **Wake & Control**: `"Hey EVO"` · `"Stop EVO"` (standby) · `"Shut down EVO"` (exit) · move mouse/type anytime to cancel immediately
- **Apps & Browsers**: `"Open Brave"`, `"Open YouTube"`, `"Close left tab in Brave"`, `"Switch to right tab"`, `"Open Instagram"`
- **Same-Page Search & Clicks**: `"Search Matrices"` (searches inside already-open YouTube/Instagram/etc.), `"Click on the Matrix video"`, `"Click on the video once"`
- **Media & Volume**: `"Pause this video"`, `"Resume video"`, `"Fast forward 20 seconds"`, `"Rewind 10 seconds"`, `"Fullscreen"`, `"Captions"`, `"Set volume to 50 percent"`, `"Increase volume by 20"`, `"Mute volume"`
- **Timers, Notes & Reminders**: `"Set a timer of 5 minutes"`, `"Display the timer"`, `"Take a note Buy charger"`, `"Remind me to submit assignment"`
- **Multi-Step Automation (up to 15 steps)**:
  `"Open Brave, open YouTube, search Engineering Mathematics, wait 2 seconds, click on first year engineering matrix, pause this video, set volume to 50 percent, and create a note Review Matrices"`

---

## Build Standalone `.app` & `.dmg` Locally

```bash
chmod +x scripts/build_macos_app.sh install.sh "Install & Run EVO.command"
./scripts/build_macos_app.sh
```

Outputs in `dist/`:
- `dist/EVO AI.app`
- `dist/EVO-AI-macOS-arm64.dmg`
- `dist/EVO-AI-macOS-arm64.zip`

---

## Pushing Cleanly to GitHub

Personal voiceprints (`data/voice/`), screenshots (`data/screenshots/`), `.venv/`, and backups are excluded via `.gitignore`.
To push source + release workflow to GitHub:

```bash
git init
git add .
git commit -m "Release EVO AI standalone macOS assistant"
git branch -M main
git remote add origin https://github.com/pranavagrawalll/EVO-AI.git
git push -u origin main
git tag v1.0.0
git push origin v1.0.0   # automatically triggers GitHub Release DMG build, or upload dist/EVO-AI-macOS-arm64.dmg manually
```
