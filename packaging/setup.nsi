Target amd64-unicode
RequestExecutionLevel user
!include "MUI2.nsh"

Name "ELLA"
OutFile "ELLA-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\ELLA Search"
SetCompressor /SOLID lzma
SetCompressorDictSize 16
SetDatablockOptimize on
BrandingText "ELLA   ·   Local document search"
VIProductVersion "1.0.0.0"
VIAddVersionKey "FileVersion" "1.0.0"
VIAddVersionKey "ProductVersion" "1.0.0"
VIAddVersionKey "FileDescription" "ELLA installer"
VIAddVersionKey "ProductName" "ELLA"
VIAddVersionKey "LegalCopyright" "Copyright ELLA contributors"

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ELLASearch"
!define RUN_KEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define MUI_ICON "ella.ico"
!define MUI_UNICON "ella.ico"
!define MUI_WELCOMEPAGE_TITLE "Install ELLA"
!define MUI_WELCOMEPAGE_TEXT "Search documents, scans and Obsidian notes on this PC.$\r$\n$\r$\nELLA installs for your account and includes offline text recognition. Sharing with AI assistants is off by default.$\r$\n$\r$\nIf ELLA is already running, quit it from the system tray and close any clients connected to its MCP server."
!define MUI_FINISHPAGE_RUN "$INSTDIR\ELLA.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open ELLA"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

!macro CheckRunning
    IfFileExists "$INSTDIR\runtime\python313.dll" 0 done
    retry:
        ClearErrors
        FileOpen $0 "$INSTDIR\runtime\python313.dll" a
        IfErrors busy
        FileClose $0
        Goto done
    busy:
        MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Quit ELLA from the tray and close any AI clients using its MCP server, then retry." /SD IDCANCEL IDRETRY retry
        SetErrorLevel 1
        Abort
    done:
!macroend

Section "ELLA"
    SetShellVarContext current
    SetRegView 64
    !insertmacro CheckRunning
    SetOutPath "$INSTDIR"
    File /r "ELLA\*.*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortCut "$SMPROGRAMS\ELLA Search.lnk" "$INSTDIR\ELLA.exe" "" "$INSTDIR\ELLA.exe" 0
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "ELLA"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "1.0.0"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\ELLA.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "EstimatedSize" ${SIZE_KB}
SectionEnd

Section "Uninstall"
    SetShellVarContext current
    SetRegView 64
    !insertmacro CheckRunning
    ReadRegStr $0 HKCU "${RUN_KEY}" "ELLA Search"
    StrCmp $0 '"$INSTDIR\ELLA.exe" --background' 0 +2
        DeleteRegValue HKCU "${RUN_KEY}" "ELLA Search"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    Delete "$SMPROGRAMS\ELLA Search.lnk"
    ; Generated from the package, never recursively delete an arbitrary install location.
    !include "remove.nsh"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
