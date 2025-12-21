#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="${ROOT_DIR}/dist"
APP_NAME="NiceVoiceBot"
STAGE_DIR="${ROOT_DIR}/dist_dmg"
DMG_PATH="${ROOT_DIR}/${APP_NAME}.dmg"

if [[ ! -d "${DIST_DIR}" ]]; then
  echo "Missing dist/ directory. Run scripts/package_macos.sh first."
  exit 1
fi

if [[ ! -d "${DIST_DIR}/${APP_NAME}.app" ]]; then
  echo "Missing ${APP_NAME}.app. Run scripts/create_macos_app.sh first."
  exit 1
fi

rm -rf "${STAGE_DIR}"
mkdir -p "${STAGE_DIR}/${APP_NAME}"
cp -R "${DIST_DIR}/${APP_NAME}.app" "${STAGE_DIR}/${APP_NAME}/${APP_NAME}.app"
cp "${ROOT_DIR}/scripts/Start.command" "${STAGE_DIR}/${APP_NAME}/Start.command"
chmod +x "${STAGE_DIR}/${APP_NAME}/Start.command"

rm -f "${DMG_PATH}"
hdiutil create -volname "${APP_NAME}" -srcfolder "${STAGE_DIR}/${APP_NAME}" -ov -format UDZO "${DMG_PATH}"

echo "DMG created: ${DMG_PATH}"
