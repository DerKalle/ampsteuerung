# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
Unicode true
!include MUI2.nsh
!define NAME "Ampsteuerung"
!define REG "Software\Microsoft\Windows\CurrentVersion\Uninstall\${NAME}"
Name "${NAME} ${VERSION}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Ampsteuerung"
RequestExecutionLevel user
SetCompressor /SOLID lzma
!define MUI_ICON "amp.ico"
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION StartProgram
!define MUI_FINISHPAGE_RUN_TEXT "Ampsteuerung starten"
!define MUI_FINISHPAGE_TEXT "Fragt die Windows-Firewall beim ersten Start nach: bitte zulassen, sonst werden IPD nicht von selbst gefunden.$\r$\n$\r$\nCVR-Software und IntelliDrive müssen geschlossen sein."
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "German"
VIProductVersion "${VERSION}.0.0"
VIAddVersionKey "ProductName" "${NAME}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "FileDescription" "Ampsteuerung für CVR DSP-3004 und LAB.gruppen IPD2400"
VIAddVersionKey "LegalCopyright" "TMF Veranstaltungstechnik"
; The program must have ended. Otherwise its files cannot be replaced
!macro CheckNotRunning
  try_again:
  IfFileExists "$INSTDIR\python\pythonw.exe" 0 not_running
  ClearErrors
  FileOpen $0 "$INSTDIR\python\pythonw.exe" a
  IfErrors 0 close
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Ampsteuerung läuft noch. Bitte in der Oberfläche unter Programm beenden, dann Wiederholen." /SD IDCANCEL IDRETRY try_again
  Abort
  close:
  FileClose $0
  not_running:
!macroend
Function StartProgram
  SetOutPath "$INSTDIR\programm"
  Exec '"$INSTDIR\python\pythonw.exe" ampsteuerung.py'
FunctionEnd
Section
  !insertmacro CheckNotRunning
  ; Parts of older versions that do not exist any more
  RMDir /r "$INSTDIR\programm\__pycache__"
  RMDir /r "$INSTDIR\programm\ui"
  RMDir /r "$INSTDIR\programm\ampcontrol"
  Delete "$INSTDIR\programm\*.py"
  Delete "$INSTDIR\programm\vorlage.*"
  SetOutPath "$INSTDIR"
  File /r "${CONTENT}/*"
  SetOutPath "$INSTDIR\programm"
  CreateShortcut "$SMPROGRAMS\Ampsteuerung.lnk" "$INSTDIR\python\pythonw.exe" "ampsteuerung.py" "$INSTDIR\amp.ico"
  CreateShortcut "$DESKTOP\Ampsteuerung.lnk" "$INSTDIR\python\pythonw.exe" "ampsteuerung.py" "$INSTDIR\amp.ico"
  WriteUninstaller "$INSTDIR\Entfernen.exe"
  WriteRegStr HKCU "${REG}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${REG}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${REG}" "DisplayIcon" "$INSTDIR\amp.ico"
  WriteRegStr HKCU "${REG}" "UninstallString" '"$INSTDIR\Entfernen.exe"'
SectionEnd
Section "Uninstall"
  !insertmacro CheckNotRunning
  Delete "$SMPROGRAMS\Ampsteuerung.lnk"
  Delete "$DESKTOP\Ampsteuerung.lnk"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\programm\__pycache__"
  RMDir /r "$INSTDIR\programm\ui"
  RMDir /r "$INSTDIR\programm\ampcontrol"
  Delete "$INSTDIR\programm\*.*"
  Delete "$INSTDIR\*.*"
  DeleteRegKey HKCU "${REG}"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Auch eigene Presets, Sicherungen und Aufzeichnungen löschen?" /SD IDNO IDNO keep
  RMDir /r "$INSTDIR\programm"
  keep:
  RMDir "$INSTDIR\programm"
  RMDir "$INSTDIR"
SectionEnd
