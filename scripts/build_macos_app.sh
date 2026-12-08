#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_NAME="EVO AI"
BUNDLE_NAME="${APP_NAME}.app"
VERSION="${EVO_VERSION:-1.0.0}"

DIST_DIR="$ROOT_DIR/dist"
BUILD_DIR="$ROOT_DIR/build/macos"
APP_DIR="$DIST_DIR/$BUNDLE_NAME"
CONTENTS_DIR="$APP_DIR/Contents"
MACOS_DIR="$CONTENTS_DIR/MacOS"
RES_DIR="$CONTENTS_DIR/Resources"
DMG_STAGE="$BUILD_DIR/dmg_stage"
DMG_PATH="$DIST_DIR/EVO-AI-macOS-arm64.dmg"
ZIP_PATH="$DIST_DIR/EVO-AI-macOS-arm64.zip"

echo "========================================"
echo "  Building Standalone macOS App & DMG"
echo "========================================"

rm -rf "$APP_DIR" "$DMG_STAGE" "$BUILD_DIR/AppIcon.iconset" "$BUILD_DIR/launcher.c"
mkdir -p "$MACOS_DIR" "$RES_DIR" "$DIST_DIR" "$DMG_STAGE"

# 1. Generate macOS AppIcon.icns (with PIL + iconutil fallback-safe)
ICON_PNG="$BUILD_DIR/icon_1024.png"
ICONSET_DIR="$BUILD_DIR/AppIcon.iconset"
mkdir -p "$ICONSET_DIR"

PYTHON_FOR_ICON="$ROOT_DIR/.venv/bin/python"
if [[ ! -x "$PYTHON_FOR_ICON" ]]; then
  PYTHON_FOR_ICON="$(command -v python3)"
fi

"$PYTHON_FOR_ICON" - "$ICON_PNG" <<'PYEOF'
import math, sys
from PIL import Image, ImageDraw, ImageFont

out_path = sys.argv[1]
size = 1024
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

# Rounded dark obsidian tile
margin = 48
draw.rounded_rectangle(
    [margin, margin, size - margin, size - margin],
    radius=210,
    fill=(14, 18, 30, 255),
    outline=(56, 189, 248, 90),
    width=6,
)

# Glowing cyan/blue/indigo orbital rings
cx = cy = size // 2
for r, col, w in [
    (315, (56, 189, 248, 55), 26),
    (270, (99, 102, 241, 140), 18),
    (225, (34, 211, 238, 220), 14),
]:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=w)

# Inner core gradient-style disc
draw.ellipse([cx - 175, cy - 175, cx + 175, cy + 175], fill=(20, 29, 48, 255))

# Minimalist waveform bars inside core
bars = [0.35, 0.72, 1.0, 0.65, 0.88, 0.45, 0.30]
bar_w = 24
gap = 18
start_x = cx - ((len(bars) * bar_w + (len(bars) - 1) * gap) // 2)
for i, h_frac in enumerate(bars):
    bh = int(160 * h_frac)
    x0 = start_x + i * (bar_w + gap)
    y0 = cy - bh // 2
    col = (56, 189, 248, 255) if i % 2 == 0 else (129, 140, 248, 255)
    draw.rounded_rectangle([x0, y0, x0 + bar_w, y0 + bh], radius=12, fill=col)

img.save(out_path, "PNG")
PYEOF

for sz in 16 32 128 256 512; do
  sips -z "$sz" "$sz" "$ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
  sz2=$((sz * 2))
  sips -z "$sz2" "$sz2" "$ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET_DIR" -o "$RES_DIR/AppIcon.icns"

# 2. Copy clean application source (no __pycache__, no user screenshots/voiceprints/backups)
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
  "$ROOT_DIR/src/" "$RES_DIR/src/"
cp "$ROOT_DIR/requirements.txt" "$RES_DIR/requirements.txt"
cp "$ROOT_DIR/pyproject.toml" "$RES_DIR/pyproject.toml"
cp "$ROOT_DIR/README.md" "$RES_DIR/README.md"

# Bundle lightweight local ONNX models if present (never copy user enrollment or screenshots!)
MODELS_DST="$RES_DIR/data/models"
mkdir -p "$MODELS_DST"
if [[ -f "$ROOT_DIR/data/models/keywords.txt" ]]; then
  cp "$ROOT_DIR/data/models/keywords.txt" "$MODELS_DST/keywords.txt"
fi
KWS_NAME="sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
if [[ -d "$ROOT_DIR/data/models/$KWS_NAME" ]]; then
  mkdir -p "$MODELS_DST/$KWS_NAME"
  for f in \
    tokens.txt \
    encoder-epoch-13-avg-2-chunk-16-left-64.onnx \
    decoder-epoch-13-avg-2-chunk-16-left-64.onnx \
    joiner-epoch-13-avg-2-chunk-16-left-64.onnx
  do
    if [[ -f "$ROOT_DIR/data/models/$KWS_NAME/$f" ]]; then
      cp "$ROOT_DIR/data/models/$KWS_NAME/$f" "$MODELS_DST/$KWS_NAME/$f"
    fi
  done
fi
if [[ -f "$ROOT_DIR/data/models/speaker_verification/speaker_model.onnx" ]]; then
  mkdir -p "$MODELS_DST/speaker_verification"
  cp "$ROOT_DIR/data/models/speaker_verification/speaker_model.onnx" \
    "$MODELS_DST/speaker_verification/speaker_model.onnx"
fi

# 3. Write runtime bootstrap launcher script inside Resources
cat > "$RES_DIR/launch_evo.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

RES_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_SUPPORT_DIR="$HOME/Library/Application Support/EVO AI"
VENV_DIR="$APP_SUPPORT_DIR/.venv"
DATA_DIR="$APP_SUPPORT_DIR/data"

export EVO_PACKAGED=1
export EVO_ROOT_DIR="$RES_DIR"
export EVO_DATA_DIR="$DATA_DIR"
export PYTHONPATH="$RES_DIR${PYTHONPATH:+:$PYTHONPATH}"

mkdir -p "$APP_SUPPORT_DIR" "$DATA_DIR"

echo "========================================"
echo "               EVO AI"
echo "    Local Privacy-First Mac Assistant"
echo "========================================"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "[ERROR] EVO AI requires Apple Silicon (M1/M2/M3/M4, macOS 14+)."
  read -r -p "Press ENTER to close..."
  exit 1
fi

find_python() {
  local candidates=(
    "${EVO_PYTHON:-}"
    "/opt/homebrew/bin/python3.13"
    "/opt/homebrew/bin/python3.12"
    "/opt/homebrew/bin/python3.11"
    "$(command -v python3.13 2>/dev/null || true)"
    "$(command -v python3.12 2>/dev/null || true)"
    "$(command -v python3.11 2>/dev/null || true)"
    "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3"
    "/opt/homebrew/bin/python3"
    "/opt/anaconda3/bin/python3"
    "$(command -v python3 2>/dev/null || true)"
  )
  for py in "${candidates[@]}"; do
    [[ -n "$py" && -x "$py" ]] || continue
    if "$py" -c 'import sys, platform; raise SystemExit(0 if (sys.version_info >= (3, 11) and platform.machine() == "arm64") else 1)' 2>/dev/null; then
      echo "$py"
      return 0
    fi
  done
  return 1
}

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  echo "[First-Run Setup] Preparing isolated Python runtime in:"
  echo "  $VENV_DIR"
  if PYTHON_BIN="$(find_python)"; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
  elif command -v uv >/dev/null 2>&1; then
    uv venv --python 3.12 "$VENV_DIR"
  else
    echo ""
    echo "[ERROR] Python 3.11+ (Apple Silicon arm64) is required on first launch."
    echo "Install it once with Homebrew:"
    echo "  brew install python@3.12"
    echo "Then open EVO AI again."
    read -r -p "Press ENTER to close..."
    exit 1
  fi
fi

STAMP_FILE="$VENV_DIR/.evo_deps_sha"
REQ_SHA="$(shasum -a 256 "$RES_DIR/requirements.txt" | awk '{print $1}')"

if [[ ! -f "$STAMP_FILE" ]] || [[ "$(cat "$STAMP_FILE" 2>/dev/null || true)" != "$REQ_SHA" ]]; then
  echo "[First-Run Setup] Installing local AI dependencies (one-time)..."
  "$VENV_DIR/bin/python" -m pip install --upgrade pip
  "$VENV_DIR/bin/python" -m pip install -r "$RES_DIR/requirements.txt"
  echo "$REQ_SHA" > "$STAMP_FILE"
fi

cd "$RES_DIR"
exec "$VENV_DIR/bin/python" -m src.app "$@"
EOF
chmod +x "$RES_DIR/launch_evo.sh"

# 4. Compile native arm64 Mach-O launcher binary
cat > "$BUILD_DIR/launcher.c" <<'CEOF'
#include <limits.h>
#include <mach-o/dyld.h>
#include <libgen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    char exe_buf[PATH_MAX];
    uint32_t size = sizeof(exe_buf);
    if (_NSGetExecutablePath(exe_buf, &size) != 0) {
        return 1;
    }

    char real_exe[PATH_MAX];
    if (!realpath(exe_buf, real_exe)) {
        return 1;
    }

    char *macos_dir = dirname(real_exe);
    char contents_dir[PATH_MAX];
    snprintf(contents_dir, sizeof(contents_dir), "%s/..", macos_dir);

    char resolved_contents[PATH_MAX];
    if (!realpath(contents_dir, resolved_contents)) {
        return 1;
    }

    char launch_script[PATH_MAX];
    snprintf(launch_script, sizeof(launch_script), "%s/Resources/launch_evo.sh", resolved_contents);

    const char *no_term = getenv("EVO_NO_NEW_TERMINAL");
    if (no_term && strcmp(no_term, "1") == 0) {
        char **child_argv = calloc((size_t)argc + 2, sizeof(char *));
        child_argv[0] = "/bin/bash";
        child_argv[1] = launch_script;
        for (int i = 1; i < argc; i++) {
            child_argv[i + 1] = argv[i];
        }
        execv("/bin/bash", child_argv);
        return 1;
    }

    char cmd[PATH_MAX * 2];
    snprintf(
        cmd,
        sizeof(cmd),
        "osascript -e 'tell application \"Terminal\"' "
        "-e 'activate' "
        "-e 'do script \"\\\"%s\\\"\"' "
        "-e 'end tell'",
        launch_script
    );
    int rc = system(cmd);
    return (rc == 0) ? 0 : 1;
}
CEOF

cc -arch arm64 -O2 "$BUILD_DIR/launcher.c" -o "$MACOS_DIR/$APP_NAME"
chmod +x "$MACOS_DIR/$APP_NAME"

# 5. Write Info.plist
cat > "$CONTENTS_DIR/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleExecutable</key>
    <string>${APP_NAME}</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>com.evoai.desktop</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>${VERSION}</string>
    <key>CFBundleVersion</key>
    <string>${VERSION}</string>
    <key>LSMinimumSystemVersion</key>
    <string>14.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSMicrophoneUsageDescription</key>
    <string>EVO AI listens locally for the 'Hey EVO' wake phrase and verifies your voice on-device.</string>
    <key>NSAppleEventsUsageDescription</key>
    <string>EVO AI controls Safari, Brave, Notes, Reminders, Spotify, Music, and Clock locally via Apple Events.</string>
    <key>NSScreenCaptureUsageDescription</key>
    <string>EVO AI reads on-screen text locally via Apple Vision OCR so it can click items you ask for.</string>
</dict>
</plist>
EOF

# 6. Ad-hoc sign the app bundle
codesign --force --deep --sign - "$APP_DIR"

# 7. Package DMG (with /Applications drag-and-drop link) and ZIP
cp -R "$APP_DIR" "$DMG_STAGE/$BUNDLE_NAME"
ln -s /Applications "$DMG_STAGE/Applications"

rm -f "$DMG_PATH" "$ZIP_PATH"
hdiutil create -volname "$APP_NAME" -srcfolder "$DMG_STAGE" -ov -format UDZO "$DMG_PATH" >/dev/null
(cd "$DIST_DIR" && ditto -c -k --sequesterRsrc --keepParent "$BUNDLE_NAME" "$(basename "$ZIP_PATH")")

rm -rf "$BUILD_DIR"

echo ""
echo "[OK] Built standalone app : $APP_DIR"
echo "[OK] Built DMG installer  : $DMG_PATH ($(du -sh "$DMG_PATH" | awk '{print $1}'))"
echo "[OK] Built ZIP archive    : $ZIP_PATH ($(du -sh "$ZIP_PATH" | awk '{print $1}'))"
