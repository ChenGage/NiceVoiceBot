Packaging Guide (Selenium Version)
=================================

This app is packaged as a self-contained executable that bundles:
- ffmpeg
- chromedriver
- chrome/chromium (recommended)

You must build on each target OS.

Directory Layout
----------------
Place platform-specific binaries under `bin/`:

macOS:
- bin/ffmpeg
- bin/chromedriver
- bin/Chrome.app   (full app bundle)

Windows:
- bin/ffmpeg.exe
- bin/chromedriver.exe
- bin/chrome.exe

Runtime Overrides (optional)
----------------------------
You can override bundled paths with env vars:
- NICEVOICE_FFMPEG
- NICEVOICE_CHROMEDRIVER
- NICEVOICE_CHROME

Build: macOS
------------
1) Create a virtual environment and install dependencies:
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   pip install pyinstaller

2) (Optional) Auto-download latest dependencies:
   bash scripts/download_deps_macos.sh

3) Ensure `bin/` is populated, then run:
   bash scripts/package_macos.sh

Output is in `dist/server`.

Installer: macOS (DMG)
----------------------
1) Build the binary first:
   bash scripts/package_macos.sh

2) Create .app bundle:
   bash scripts/create_macos_app.sh

3) Create DMG:
   bash scripts/package_macos_dmg.sh

Output is `NiceVoiceBot.dmg`.

Build: Windows (PowerShell)
---------------------------
1) Create a virtual environment and install dependencies:
   python -m venv venv
   .\\venv\\Scripts\\Activate.ps1
   pip install -r requirements.txt
   pip install pyinstaller

2) (Optional) Auto-download latest dependencies:
   powershell -ExecutionPolicy Bypass -File scripts\\download_deps_windows.ps1

3) Ensure `bin/` is populated, then run:
   powershell -ExecutionPolicy Bypass -File scripts\\package_windows.ps1

Output is in `dist\\server.exe`.

Installer: Windows (Inno Setup)
-------------------------------
1) Build the binary first (on Windows):
   powershell -ExecutionPolicy Bypass -File scripts\\package_windows.ps1

2) Install Inno Setup, then build with:
   ISCC.exe scripts\\installer_windows.iss

Output is `NiceVoiceBotInstaller.exe`.

Notes
-----
- If you don't bundle Chrome, the user must have Chrome installed and
  the chromedriver version must match.
- On macOS, you may need to allow the downloaded chromedriver/ffmpeg in
  System Settings -> Privacy & Security.
