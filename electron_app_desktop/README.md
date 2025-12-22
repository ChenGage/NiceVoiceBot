Electron Desktop Wrapper (Stable)
================================

This Electron app launches the existing Python server and opens the UI.
It keeps the original codebase intact and is intended for macOS/Windows builds.

Setup
-----
1) Install Node.js
2) Install dependencies:
   npm install
3) Install Python deps (dev run):
   bash ../scripts/setup_python_env.sh

Run
---
From this folder:
  npm start

Build Installer
---------------
macOS (DMG):
  npm run build:mac

Windows (NSIS):
  npm run build:win

Note: This also produces a portable EXE in dist/ if the installer fails.

Notes
-----
- Set NICEVOICE_PYTHON to override the Python executable path.
- The app expects server.py one level above this folder.
- On Windows, Python 3 must be installed (or set NICEVOICE_PYTHON).
  
- Packaged builds read bundled Chrome/ffmpeg/chromedriver from `../bin`.
- Runtime logs are written to the Electron userData directory (server.log).
  
Packaged App
-----------
- Packaged builds expect `server_dist/server(.exe)` in app resources.
- GitHub Actions (Windows) builds `server.exe` into `server_dist/`.
