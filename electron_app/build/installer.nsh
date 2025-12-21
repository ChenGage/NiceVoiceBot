
!macro customInit
  LogSet on
  ; Try to close a running app before install
  ExecWait 'taskkill /F /IM NiceVoiceBot.exe'
  ExecWait 'taskkill /F /IM nicevoicebot-electron.exe'
!macroend

!macro preInit
  LogSet on
  ShowInstDetails show
  SetAutoClose false
  ; Ensure processes are terminated before NSIS checks
  ExecWait 'taskkill /F /IM NiceVoiceBot.exe'
  ExecWait 'taskkill /F /IM nicevoicebot-electron.exe'
!macroend

!macro customUnInit
  ; Ensure app is closed before uninstall
  ExecWait 'taskkill /F /IM NiceVoiceBot.exe'
  ExecWait 'taskkill /F /IM nicevoicebot-electron.exe'
!macroend

Function .onInstFailed
  MessageBox MB_ICONSTOP "安装失败。请关闭正在运行的 NiceVoiceBot 后重试。若需要日志，请使用 /LOG=install.log 运行安装包。"
FunctionEnd
