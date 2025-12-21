#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${ROOT_DIR}/bin"
mkdir -p "${BIN_DIR}"

TMP_DIR="$(mktemp -d)"
cleanup() { rm -rf "${TMP_DIR}"; }
trap cleanup EXIT

JSON_URL="https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json"
JSON_FILE="${TMP_DIR}/cft.json"

echo "Downloading Chrome for Testing metadata..."
curl -fsSL "${JSON_URL}" -o "${JSON_FILE}"

PLATFORM="mac-arm64"

get_url() {
  local product="$1"
  python3 - <<PY
import json
data=json.load(open("${JSON_FILE}"))
downloads=data["channels"]["Stable"]["downloads"]["${product}"]
for d in downloads:
    if d["platform"]=="${PLATFORM}":
        print(d["url"])
        break
PY
}

chrome_url="$(get_url chrome)"
driver_url="$(get_url chromedriver)"

if [[ -z "${chrome_url}" || -z "${driver_url}" ]]; then
  echo "Failed to resolve Chrome/Driver download URLs."
  exit 1
fi

echo "Downloading Chrome..."
curl -fsSL "${chrome_url}" -o "${TMP_DIR}/chrome.zip"
unzip -q "${TMP_DIR}/chrome.zip" -d "${TMP_DIR}/chrome"

echo "Downloading ChromeDriver..."
curl -fsSL "${driver_url}" -o "${TMP_DIR}/chromedriver.zip"
unzip -q "${TMP_DIR}/chromedriver.zip" -d "${TMP_DIR}/chromedriver"

echo "Installing Chrome app bundle..."
CHROME_APP="$(find "${TMP_DIR}/chrome" -type d -name 'Google Chrome for Testing.app' -o -name 'Google Chrome.app' | head -n 1)"
if [[ -z "${CHROME_APP}" ]]; then
  echo "Chrome app bundle not found in archive."
  exit 1
fi
rm -rf "${BIN_DIR}/Chrome.app"
cp -R "${CHROME_APP}" "${BIN_DIR}/Chrome.app"

echo "Installing ChromeDriver..."
DRIVER_BIN="$(find "${TMP_DIR}/chromedriver" -type f -name 'chromedriver' | head -n 1)"
if [[ -z "${DRIVER_BIN}" ]]; then
  echo "ChromeDriver binary not found in archive."
  exit 1
fi
cp "${DRIVER_BIN}" "${BIN_DIR}/chromedriver"
chmod +x "${BIN_DIR}/chromedriver"

echo "Downloading ffmpeg (macOS arm64)..."
FFMPEG_URL="https://evermeet.cx/ffmpeg/getrelease/zip"
curl -fsSL "${FFMPEG_URL}" -o "${TMP_DIR}/ffmpeg.zip"
unzip -q "${TMP_DIR}/ffmpeg.zip" -d "${TMP_DIR}/ffmpeg"
if [[ ! -f "${TMP_DIR}/ffmpeg/ffmpeg" ]]; then
  echo "ffmpeg binary not found in archive."
  exit 1
fi
cp "${TMP_DIR}/ffmpeg/ffmpeg" "${BIN_DIR}/ffmpeg"
chmod +x "${BIN_DIR}/ffmpeg"

echo "Done. Binaries saved to bin/:"
ls -1 "${BIN_DIR}"
