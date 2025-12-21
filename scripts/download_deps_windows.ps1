$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Root
$Bin = Join-Path $Root "bin"
New-Item -ItemType Directory -Force -Path $Bin | Out-Null

$Tmp = Join-Path $env:TEMP ("nicevoice_deps_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $Tmp | Out-Null

try {
  $JsonUrl = "https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json"
  $JsonFile = Join-Path $Tmp "cft.json"
  Write-Host "Downloading Chrome for Testing metadata..."
  Invoke-WebRequest -Uri $JsonUrl -OutFile $JsonFile
  $json = Get-Content $JsonFile | ConvertFrom-Json

  $Platform = "win64"
  $chromeUrl = ($json.channels.Stable.downloads.chrome | Where-Object { $_.platform -eq $Platform }).url
  $driverUrl = ($json.channels.Stable.downloads.chromedriver | Where-Object { $_.platform -eq $Platform }).url

  if (-not $chromeUrl -or -not $driverUrl) {
    throw "Failed to resolve Chrome/Driver download URLs."
  }

  Write-Host "Downloading Chrome..."
  $chromeZip = Join-Path $Tmp "chrome.zip"
  Invoke-WebRequest -Uri $chromeUrl -OutFile $chromeZip
  Expand-Archive -Path $chromeZip -DestinationPath (Join-Path $Tmp "chrome") -Force

  Write-Host "Downloading ChromeDriver..."
  $driverZip = Join-Path $Tmp "chromedriver.zip"
  Invoke-WebRequest -Uri $driverUrl -OutFile $driverZip
  Expand-Archive -Path $driverZip -DestinationPath (Join-Path $Tmp "chromedriver") -Force

  $chromeExe = Get-ChildItem -Path (Join-Path $Tmp "chrome") -Recurse -Filter "chrome.exe" | Select-Object -First 1
  if (-not $chromeExe) { throw "chrome.exe not found in archive." }
  Copy-Item $chromeExe.FullName (Join-Path $Bin "chrome.exe") -Force

  $driverExe = Get-ChildItem -Path (Join-Path $Tmp "chromedriver") -Recurse -Filter "chromedriver.exe" | Select-Object -First 1
  if (-not $driverExe) { throw "chromedriver.exe not found in archive." }
  Copy-Item $driverExe.FullName (Join-Path $Bin "chromedriver.exe") -Force

  Write-Host "Downloading ffmpeg (win64)..."
  $ffmpegUrl = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
  $ffmpegZip = Join-Path $Tmp "ffmpeg.zip"
  Invoke-WebRequest -Uri $ffmpegUrl -OutFile $ffmpegZip
  Expand-Archive -Path $ffmpegZip -DestinationPath (Join-Path $Tmp "ffmpeg") -Force
  $ffmpegExe = Get-ChildItem -Path (Join-Path $Tmp "ffmpeg") -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
  if (-not $ffmpegExe) { throw "ffmpeg.exe not found in archive." }
  Copy-Item $ffmpegExe.FullName (Join-Path $Bin "ffmpeg.exe") -Force

  Write-Host "Done. Binaries saved to bin/:"
  Get-ChildItem $Bin
}
finally {
  Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}
