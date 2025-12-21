#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${ROOT_DIR}/bin"

if [[ ! -d "${BIN_DIR}" ]]; then
  echo "Missing bin/ directory. See PACKAGING.md for required files."
  exit 1
fi

REQ_FILES=(
  "${BIN_DIR}/ffmpeg"
  "${BIN_DIR}/chromedriver"
)

for f in "${REQ_FILES[@]}"; do
  if [[ ! -f "${f}" ]]; then
    echo "Missing required file: ${f}"
    exit 1
  fi
done

CHROME_FLAG=()
if [[ -d "${BIN_DIR}/Chrome.app" ]]; then
  CHROME_FLAG=(--add-data "${BIN_DIR}/Chrome.app:bin/Chrome.app")
else
  echo "Warning: bin/Chrome.app not found. The target machine must have Chrome installed."
fi

cd "${ROOT_DIR}"
pyinstaller --noconfirm --onefile server.py \
  --add-binary "${BIN_DIR}/ffmpeg:bin" \
  --add-binary "${BIN_DIR}/chromedriver:bin" \
  --add-data "${ROOT_DIR}/static:static" \
  "${CHROME_FLAG[@]}"

rm -rf "${ROOT_DIR}/dist/static"
cp -R "${ROOT_DIR}/static" "${ROOT_DIR}/dist/static"

echo "Build complete: dist/server"
