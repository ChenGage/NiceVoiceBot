!macro customInit
  ; Try to close a running app before install
  ExecWait 'taskkill /F /IM "NiceVoiceBot Desktop.exe"'
  ExecWait 'taskkill /F /IM NiceVoiceBot.exe'
  ExecWait 'taskkill /F /IM nicevoicebot-desktop.exe'
!macroend

!macro preInit
  ; Ensure processes are terminated before NSIS checks
  ExecWait 'taskkill /F /IM "NiceVoiceBot Desktop.exe"'
  ExecWait 'taskkill /F /IM NiceVoiceBot.exe'
  ExecWait 'taskkill /F /IM nicevoicebot-desktop.exe'
!macroend

!macro customUnInit
  ; Ensure app is closed before uninstall
  ExecWait 'taskkill /F /IM "NiceVoiceBot Desktop.exe"'
  ExecWait 'taskkill /F /IM NiceVoiceBot.exe'
  ExecWait 'taskkill /F /IM nicevoicebot-desktop.exe'
!macroend

Function .onInstFailed
  MessageBox MB_ICONSTOP "安装失败。请关闭正在运行的 NiceVoiceBot Desktop 后重试。若需要日志，请使用 /LOG=install.log 运行安装包。"
FunctionEnd
