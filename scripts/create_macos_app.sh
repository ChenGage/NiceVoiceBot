#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="${ROOT_DIR}/dist"
APP_NAME="NiceVoiceBot"
APP_DIR="${ROOT_DIR}/dist/${APP_NAME}.app"
CONTENTS_DIR="${APP_DIR}/Contents"
MACOS_DIR="${CONTENTS_DIR}/MacOS"
RES_DIR="${CONTENTS_DIR}/Resources"

if [[ ! -d "${DIST_DIR}" ]]; then
  echo "Missing dist/ directory. Run scripts/package_macos.sh first."
  exit 1
fi

rm -rf "${APP_DIR}"
mkdir -p "${MACOS_DIR}" "${RES_DIR}"

cat > "${CONTENTS_DIR}/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>${APP_NAME}</string>
  <key>CFBundleDisplayName</key>
  <string>${APP_NAME}</string>
  <key>CFBundleIdentifier</key>
  <string>com.nicevoice.bot</string>
  <key>CFBundleVersion</key>
  <string>1.0.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundleExecutable</key>
  <string>launcher</string>
  <key>LSUIElement</key>
  <true/>
</dict>
</plist>
PLIST

cat > "${MACOS_DIR}/launcher" <<'LAUNCHER'
#!/bin/bash
DIR="$(cd "$(dirname "$0")/.." && pwd)"
RES_DIR="${DIR}/Resources"
cd "${RES_DIR}"
chmod +x ./server 2>/dev/null
./server >/dev/null 2>&1 &
sleep 2
open "http://127.0.0.1:8000"
LAUNCHER
chmod +x "${MACOS_DIR}/launcher"

# Copy runtime payload
cp -R "${DIST_DIR}/server" "${RES_DIR}/server"
cp -R "${DIST_DIR}/static" "${RES_DIR}/static"
cp -R "${DIST_DIR}/Saved_Audio" "${RES_DIR}/Saved_Audio" 2>/dev/null || true
cp -R "${DIST_DIR}/NiceVoice_UserData_Web" "${RES_DIR}/NiceVoice_UserData_Web" 2>/dev/null || true
cp -R "${DIST_DIR}/voices_cache.json" "${RES_DIR}/voices_cache.json" 2>/dev/null || true
if [[ -d "${DIST_DIR}/bin" ]]; then
  cp -R "${DIST_DIR}/bin" "${RES_DIR}/bin"
fi

echo "App created: ${APP_DIR}"
