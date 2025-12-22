#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "${ROOT_DIR}"
python3 -m pip install --upgrade pip
python3 -m pip install pyinstaller fastapi uvicorn selenium webdriver-manager

rm -rf build dist server_dist
mkdir -p server_dist
pyinstaller --noconfirm --onefile server.py --name server
cp -f dist/server server_dist/server
touch server_dist/server.exe

echo "Built server_dist/server"
