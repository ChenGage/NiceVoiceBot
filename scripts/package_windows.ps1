$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Root
$Bin = Join-Path $Root "bin"

if (-not (Test-Path $Bin)) {
  Write-Host "Missing bin/ directory. See PACKAGING.md for required files."
  exit 1
}

$Req = @(
  (Join-Path $Bin "ffmpeg.exe"),
  (Join-Path $Bin "chromedriver.exe")
)

foreach ($f in $Req) {
  if (-not (Test-Path $f)) {
    Write-Host "Missing required file: $f"
    exit 1
  }
}

$Chrome = Join-Path $Bin "chrome.exe"
$ChromeFlag = ""
if (Test-Path $Chrome) {
  $ChromeFlag = "--add-binary `"$Chrome;bin`""
} else {
  Write-Host "Warning: bin/chrome.exe not found. The target machine must have Chrome installed."
}

Set-Location $Root
pyinstaller --noconfirm --onefile server.py `
  --add-binary "$Bin\ffmpeg.exe;bin" `
  --add-binary "$Bin\chromedriver.exe;bin" `
  --add-data "$Root\static;static" `
  $ChromeFlag

if (Test-Path (Join-Path $Root "dist\static")) {
  Remove-Item -Recurse -Force (Join-Path $Root "dist\static")
}
Copy-Item -Recurse -Force (Join-Path $Root "static") (Join-Path $Root "dist\static")

Write-Host "Build complete: dist\server.exe"
