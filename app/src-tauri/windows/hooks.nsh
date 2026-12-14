; NSIS installer hooks (bundle > windows > nsis > installerHooks). The installer runs
; elevated (installMode perMachine), and so does what it starts.

; With the files in place: set up the service, or upgrade it with rollback.
!macro NSIS_HOOK_POSTINSTALL
  DetailPrint "Setting up the Powerhouse service (ph install)"
  nsExec::ExecToLog '"$INSTDIR\ph.exe" install'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONEXCLAMATION|MB_OK "The Powerhouse service could not be set up (ph install: $0). Show details has the reason. To try again, run $\"$INSTDIR\ph.exe$\" install in a terminal opened as administrator." /SD IDOK
  ${EndIf}
!macroend

; A real uninstall removes the service, its binaries and its Python, and keeps the data
; (tape, state, logs, skills, MODE, secrets). An update (/UPDATE) leaves the service to the
; new version's ph install.
!macro NSIS_HOOK_PREUNINSTALL
  ${If} $UpdateMode <> 1
    DetailPrint "Removing the Powerhouse service; the data stays"
    nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\bundle\ci\uninstall.ps1"'
    Pop $0
  ${EndIf}
!macroend
