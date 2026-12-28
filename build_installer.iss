; AbCS - Audiobook Collector Scanner
; Inno Setup 7 Installer Script (compatible with Inno Setup 6)
;
; To compile: run build_installer.bat
;
; or open this file in Inno Setup 7 IDE and press F9
;
; Version source of truth is src/build_config.py APP_VERSION.
;
; build_installer.bat passes MyAppVersion from APP_VERSION via /D.
; The fallback below is used when compiling this .iss directly in ISCC IDE.
#define MyAppName      "AbCS"
#define MyAppFullName  "AbCS - Audiobook Collector Scanner"
#ifndef MyAppVersion
    #define MyAppVersion "3.3"
#endif
#define MyAppPublisher "Aurora Accessibility"
#define MyAppURL       "https://abcs.auroraaccessibility.com/"
#define MyAppSupportURL "https://abcs.auroraaccessibility.com/"
#define MyAppUpdatesURL "https://github.com/cfdrakeNS/AbCS_Audiobook_Collector_Scanner/releases"
#define MyAppExeName   "AbCS.exe"

; ──────────────────────────────────────────────────────────────────
; [Setup] - Global installer settings
; ──────────────────────────────────────────────────────────────────
[Setup]
; AppId is a permanent GUID that identifies this app in Add/Remove Programs.
; DO NOT change this after first release or Windows will treat it as a new app.
AppId={{B3F5E8A2-7D4C-4F1E-9C2B-6A8D0E3F5C7B}

AppName={#MyAppFullName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppFullName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppSupportURL}
AppUpdatesURL={#MyAppUpdatesURL}

; Install to C:\Program Files\AbCS\ by default
DefaultDirName={autopf}\{#MyAppName}

; Start Menu folder name
DefaultGroupName={#MyAppName}
AllowNoIcons=yes

; Output: releases\AbCS-Setup.exe (version lives in the zip name, not the installer filename)
OutputDir=releases
OutputBaseFilename=AbCS-Setup

; ── Installer branding ────────────────────────────────────────────
; Icon embedded into Setup.exe itself and shown in taskbar/title bar
SetupIconFile=graphics\abcs_icon_256x256.ico

; Icon shown in Windows Add/Remove Programs after install
UninstallDisplayIcon={app}\abcs_icon_256x256.ico

; Large portrait image: left sidebar on Welcome and Finish pages
WizardImageFile=installer_graphics\abcs_wizard_164x314.png
WizardImageFileDynamicDark=installer_graphics\abcs_wizard_164x314.png

; Small square image: top-right corner on all inner wizard pages
WizardSmallImageFile=installer_graphics\abcs_small_55x55.png
WizardSmallImageFileDynamicDark=installer_graphics\abcs_small_55x55.png

LicenseFile=AbCS_License.txt

Compression=lzma2
SolidCompression=yes
; Follow Windows light/dark setting (high-contrast and /NOSTYLE skip custom dark style)
WizardStyle=modern dynamic
WizardResizable=yes

; Require Windows 10 or later
MinVersion=10.0

; Require admin rights (needed to install to Program Files)
PrivilegesRequired=admin

; 64-bit install
ArchitecturesInstallIn64BitMode=x64compatible

; ──────────────────────────────────────────────────────────────────
; [Languages]
; ──────────────────────────────────────────────────────────────────
[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

; ──────────────────────────────────────────────────────────────────
; [Messages] - Override installer window title text
; ──────────────────────────────────────────────────────────────────
[Messages]
SetupWindowTitle=Setup - {#MyAppFullName} {#MyAppVersion}

; ──────────────────────────────────────────────────────────────────
; [Tasks] - Optional install choices shown to the user
; ──────────────────────────────────────────────────────────────────
[Tasks]
; Desktop shortcut is on by default (easier to find after install for screen reader users)
Name: "desktopicon"; \
    Description: "{cm:CreateDesktopIcon}"; \
    GroupDescription: "{cm:AdditionalIcons}"

; ──────────────────────────────────────────────────────────────────
; [Files] - Files to install
; Source: the build output from PyInstaller
; DestDir: where they go on the user's machine
; ──────────────────────────────────────────────────────────────────
[Files]
; Main Executable
Source: "dist\AbCS\AbCS.exe"; DestDir: "{app}"; Flags: ignoreversion

; Optional libraries/files (onedir mode)
Source: "dist\AbCS\*.dll"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "dist\AbCS\*.pyd"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "dist\AbCS\*.txt"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

; Internal PyInstaller folder (onedir mode)
Source: "dist\AbCS\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

; Copy only the schema file, not the whole data folder
Source: "data\abcdDB_def.sql"; DestDir: "{app}\data"; Flags: ignoreversion skipifsourcedoesntexist

; Graphics sourced from _internal (onedir mode)
Source: "dist\AbCS\_internal\Graphics\*"; DestDir: "{app}\Graphics"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

; Local project graphics
Source: "graphics\abcs_icon_256x256.ico"; DestDir: "{app}"; Flags: ignoreversion

; Installer-only graphics (not copied to app folder)
Source: "installer_graphics\abcs_wizard_164x314.png"; DestDir: "{tmp}"; Flags: dontcopy
Source: "installer_graphics\abcs_small_55x55.png";    DestDir: "{tmp}"; Flags: dontcopy

Source: "AbCS_License.txt"; DestDir: "{app}"; Flags: ignoreversion
; Third-party copyright notices and license texts (Python, Qt/PySide6, Mutagen, and others).
; Regenerate with: python scripts\generate_third_party_notices.py (build_installer.bat does this).
Source: "AbCS_Third_Party_Notices.txt"; DestDir: "{app}"; Flags: ignoreversion

; User help documentation
Source: "help_docs\*"; DestDir: "{app}\help_docs"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

; ──────────────────────────────────────────────────────────────────
; [InstallDelete] - Remove stale files before installing new versions
; ──────────────────────────────────────────────────────────────────
[InstallDelete]
; Replace help_docs entirely on upgrade so removed topics do not linger
Type: filesandordirs; Name: "{app}\help_docs"

; ──────────────────────────────────────────────────────────────────
; [Icons] - Shortcuts created by the installer
; ──────────────────────────────────────────────────────────────────
[Icons]
; Start Menu
Name: "{group}\{#MyAppName}";                       Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\abcs_icon_256x256.ico"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"

; Uninstall shortcut in install folder for testers
Name: "{app}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"

; Desktop (only if user chose that task above)
Name: "{commondesktop}\{#MyAppName}"; \
    Filename: "{app}\{#MyAppExeName}"; \
    IconFilename: "{app}\abcs_icon_256x256.ico"; \
    Tasks: desktopicon

; ──────────────────────────────────────────────────────────────────
; [Run] - Actions run at the end of setup
; ──────────────────────────────────────────────────────────────────
[Run]
; Offer to launch AbCS after install completes.
; runasoriginaluser: Setup is elevated, so without this the first
; launch upgrades the administrator library, then the user's own
; start upgrades their library again.
Filename: "{app}\{#MyAppExeName}"; \
    Description: "{cm:LaunchProgram,{#MyAppName}}"; \
    Flags: nowait postinstall skipifsilent runasoriginaluser

; ──────────────────────────────────────────────────────────────────
; [UninstallDelete] - Extra cleanup the uninstaller must force-remove
; ──────────────────────────────────────────────────────────────────
[UninstallDelete]
; Cleanup extra folders that Inno Setup might leave behind
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\data"
Type: filesandordirs; Name: "{app}\Graphics"
Type: filesandordirs; Name: "{app}\help_docs"

; Remove {app} itself if empty after all other cleanup is done
Type: dirifempty;     Name: "{app}"

; ──────────────────────────────────────────────────────────────────
; [Code] - Custom Logic and Splash/Features Screen
; ──────────────────────────────────────────────────────────────────
[Code]
var
  FeaturesPage: TOutputMsgMemoWizardPage;

procedure InitializeWizard;
var
  FeaturesText: String;
begin
  { Construct the Features and Accessibility text }
  FeaturesText :=
    'FEATURES' + #13#10 +
    '• Audiobook management with full metadata.' + #13#10 +
    '• ID3 Tag Import from most audio format files.' + #13#10 +
    '• Import book lists from CSV, Excel, and ODS spreadsheets.' + #13#10 +
    '• Search the web and fetch metadata for one or many books.' + #13#10 +
    '• Advanced search and filtering.' + #13#10 +
    '• Collections, reading history, and library statistics.' + #13#10 +
    '• Want to Read and In Progress tracking with playback resume.' + #13#10 +
    '• Listen to audiobooks inside AbCS with playback controls.' + #13#10 +
    '• Send saved MP3 audiobooks to USB drives, SD cards, and Android devices over USB.' + #13#10 +
    '• Check book paths and browse to repair a book''s location.' + #13#10 +
    '• Export library metadata to CSV or JSON.' + #13#10 +
    '• Embedded audiobook cover art in Listen and Book Details.' + #13#10 +
    '• Complete keyboard navigation.' + #13#10 +
    '• Screen reader support.' + #13#10 +
    '• Scalable UI (50%-200%+).' + #13#10 +
    '• High contrast themes.' + #13#10 + #13#10 +
    'ACCESSIBILITY' + #13#10 +
    '• Designed for users with low vision and screen readers.' + #13#10 +
    '• All features include keyboard shortcuts.';

  { Create a custom page right after the Welcome page }
  FeaturesPage := CreateOutputMsgMemoPage(wpWelcome,
    'AbCS Features & Accessibility',
    'Review what AbCS can do for you.',
    'Here are the key features and accessibility tools included in this release:',
    FeaturesText);
end;
