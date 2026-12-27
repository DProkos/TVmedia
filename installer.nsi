; TVmedia installer (NSIS 3). Build: makensis installer.nsi
; Περιμένει το build\pyi-dist\TVmedia.exe (βλ. README).

Unicode true
!include "MUI2.nsh"

!define APP_NAME "TVmedia"
!define APP_VERSION "1.8.3"
!define APP_PUBLISHER "Dionysis Prokos"
!define APP_EXE "TVmedia.exe"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"

Name "${APP_NAME}"
; Σταθερό όνομα ώστε το .../releases/latest/download/TVmedia-Setup.exe να δείχνει πάντα στην τελευταία έκδοση.
OutFile "build\${APP_NAME}-Setup.exe"
; Εγκατάσταση ανά χρήστη: δεν χρειάζεται δικαιώματα διαχειριστή.
InstallDir "$LOCALAPPDATA\Programs\${APP_NAME}"
InstallDirRegKey HKCU "Software\${APP_NAME}" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma

VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
VIAddVersionKey "FileVersion" "${APP_VERSION}"
VIAddVersionKey "FileDescription" "${APP_NAME} Setup"
VIAddVersionKey "CompanyName" "${APP_PUBLISHER}"
VIAddVersionKey "LegalCopyright" "${APP_PUBLISHER}"

!define MUI_ICON "logo.ico"
!define MUI_UNICON "logo.ico"
!define MUI_ABORTWARNING

!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "$(RunText)"
; Το "show readme" της τελικής σελίδας χρησιμοποιείται για την επέκταση browser.
!define MUI_FINISHPAGE_SHOWREADME ""
!define MUI_FINISHPAGE_SHOWREADME_TEXT "$(ExtensionText)"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION InstallChromeExtension

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

; Η πρώτη γλώσσα είναι η προεπιλογή· το NSIS διαλέγει μόνο του ελληνικά σε ελληνικά Windows.
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Greek"

LangString RunText ${LANG_ENGLISH} "Launch ${APP_NAME}"
LangString RunText ${LANG_GREEK} "Εκκίνηση του ${APP_NAME}"
LangString ExtensionText ${LANG_ENGLISH} "Install the Chrome extension"
LangString ExtensionText ${LANG_GREEK} "Εγκατάσταση της επέκτασης στο Chrome"
LangString UninstallShortcut ${LANG_ENGLISH} "Uninstall ${APP_NAME}"
LangString UninstallShortcut ${LANG_GREEK} "Απεγκατάσταση ${APP_NAME}"
LangString ChromeMissing ${LANG_ENGLISH} "Google Chrome was not found.$\r$\n$\r$\nYou can install the extension later from ${APP_NAME} (the 'Chrome extension' button at the bottom of the window)."
LangString ChromeMissing ${LANG_GREEK} "Δεν βρέθηκε εγκατεστημένο Google Chrome.$\r$\n$\r$\nΜπορείς να εγκαταστήσεις την επέκταση αργότερα από το ${APP_NAME} (κουμπί 'Επέκταση Chrome' κάτω στο παράθυρο)."
LangString ChromeSteps ${LANG_ENGLISH} "The extension folder and Chrome's extensions page are now open.$\r$\n$\r$\n1) Turn on 'Developer mode' (top right).$\r$\n2) Click 'Load unpacked'.$\r$\n3) Select the folder:$\r$\n    $INSTDIR\extension"
LangString ChromeSteps ${LANG_GREEK} "Άνοιξαν ο φάκελος της επέκτασης και η σελίδα επεκτάσεων του Chrome.$\r$\n$\r$\n1) Ενεργοποίησε το 'Developer mode' (πάνω δεξιά).$\r$\n2) Πάτα 'Load unpacked'.$\r$\n3) Διάλεξε τον φάκελο:$\r$\n    $INSTDIR\extension"

Section "Install"
  ; Αν τρέχει ήδη (αναβάθμιση), το κλείνουμε ώστε να αντικατασταθεί το exe.
  nsExec::Exec 'taskkill /F /IM "${APP_EXE}"'
  Sleep 500

  SetOutPath "$INSTDIR"
  File "build\pyi-dist\${APP_EXE}"
  File "logo.ico"
  File "logo.png"
  File "README.md"
  File "README.el.md"

  RMDir /r "$INSTDIR\extension"
  SetOutPath "$INSTDIR\extension"
  File /r "extension\*.*"
  SetOutPath "$INSTDIR"

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\logo.ico"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\$(UninstallShortcut).lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\logo.ico"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\${APP_NAME}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\logo.ico"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

; Ο Chrome δεν επιτρέπει αθόρυβη εγκατάσταση επεκτάσεων εκτός Web Store, οπότε
; ανοίγουμε τη σελίδα επεκτάσεων + τον φάκελο και δείχνουμε τα 3 βήματα.
Function InstallChromeExtension
  ReadRegStr $0 HKCU "Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe" ""
  StrCmp $0 "" 0 found
  ReadRegStr $0 HKLM "Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe" ""
  StrCmp $0 "" 0 found
  MessageBox MB_ICONEXCLAMATION "$(ChromeMissing)"
  Return
  found:
  ExecShell "open" "$INSTDIR\extension"
  Exec '"$0" "chrome://extensions/"'
  MessageBox MB_ICONINFORMATION "$(ChromeSteps)"
FunctionEnd

!macro RemoveVerb EXT
  DeleteRegKey HKCU "Software\Classes\SystemFileAssociations\${EXT}\shell\TVmedia.PlayToTV"
!macroend

Section "Uninstall"
  nsExec::Exec 'taskkill /F /IM "${APP_EXE}"'
  ; Το ενσωματωμένο adb μπορεί να τρέχει ακόμα ως server.
  IfFileExists "$LOCALAPPDATA\${APP_NAME}\platform-tools\adb.exe" 0 +2
    nsExec::Exec '"$LOCALAPPDATA\${APP_NAME}\platform-tools\adb.exe" kill-server'
  Sleep 500

  RMDir /r "$LOCALAPPDATA\${APP_NAME}\platform-tools"
  RMDir "$LOCALAPPDATA\${APP_NAME}"

  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\logo.ico"
  Delete "$INSTDIR\logo.png"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\README.el.md"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\extension"
  RMDir "$INSTDIR"

  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"

  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  DeleteRegKey HKCU "Software\${APP_NAME}"
  ; Εκκίνηση με τα Windows και "Play to TV" στο δεξί κλικ (τα γράφει το ίδιο το πρόγραμμα).
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APP_NAME}"
  !insertmacro RemoveVerb ".mp4"
  !insertmacro RemoveVerb ".mkv"
  !insertmacro RemoveVerb ".avi"
  !insertmacro RemoveVerb ".mov"
  !insertmacro RemoveVerb ".webm"
  !insertmacro RemoveVerb ".m4v"
  !insertmacro RemoveVerb ".ts"
  !insertmacro RemoveVerb ".m2ts"
  !insertmacro RemoveVerb ".flv"
  !insertmacro RemoveVerb ".wmv"
  !insertmacro RemoveVerb ".mpg"
  !insertmacro RemoveVerb ".mpeg"
  !insertmacro RemoveVerb ".3gp"
  !insertmacro RemoveVerb ".vob"
  !insertmacro RemoveVerb ".srt"
  !insertmacro RemoveVerb ".vtt"
  !insertmacro RemoveVerb ".ass"
  !insertmacro RemoveVerb ".ssa"
SectionEnd
