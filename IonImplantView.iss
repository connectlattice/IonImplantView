; Inno Setup script for the IonImplantView installer.
; tools\build_windows.ps1 calls it like this:  ISCC.exe /DAppVersion=1.0 IonImplantView.iss
#ifndef AppVersion
  #error Give the version: ISCC.exe /DAppVersion=1.0 IonImplantView.iss
#endif

[Setup]
; Never change AppId: Windows uses it to recognize older versions and replace them.
AppId={{C3A7D5E2-1F64-4B8A-8E27-90B5D41F6A73}
AppName=IonImplantView
AppVersion={#AppVersion}
AppVerName=IonImplantView {#AppVersion}
AppPublisher=Team connectlattice.net
AppPublisherURL=https://connectlattice.net
AppSupportURL=https://github.com/connectlattice/IonImplantView/issues
AppUpdatesURL=https://github.com/connectlattice/IonImplantView/releases
AppCopyright=Copyright (C) 2026 Shahbaz Afzal and the IonImplantView contributors
; Installs for the current user, so no administrator password is needed. The user can choose "all users".
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\IonImplantView
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=ionimplantview.ico
WizardSmallImageFile=assets\installer.bmp
; The left side of the last page, for a screen at 100, 125, 150, 200 and 250 %. Setup takes the one with the best size, so the small letters stay sharp
WizardImageFile=assets\installer_side_100.bmp,assets\installer_side_125.bmp,assets\installer_side_150.bmp,assets\installer_side_200.bmp,assets\installer_side_250.bmp
UninstallDisplayIcon={app}\IonImplantView.exe
UninstallDisplayName=IonImplantView
Compression=lzma2/max
SolidCompression=yes
OutputDir=dist\release
OutputBaseFilename=IonImplantView_{#AppVersion}_Setup

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Files of an older version that the new one no longer has
Type: filesandordirs; Name: "{app}\_internal"
; Shortcuts of an older version. Their names hold the version, so they are not simply overwritten
Type: files; Name: "{autodesktop}\IonImplantView.lnk"
Type: files; Name: "{autodesktop}\IonImplantView ?.*.lnk"
Type: files; Name: "{autoprograms}\IonImplantView.lnk"
Type: files; Name: "{autoprograms}\IonImplantView ?.*.lnk"

[Files]
Source: "dist\IonImplantView_app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\IonImplantView {#AppVersion}"; Filename: "{app}\IonImplantView.exe"
Name: "{autodesktop}\IonImplantView {#AppVersion}"; Filename: "{app}\IonImplantView.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\IonImplantView.exe"; Description: "{cm:LaunchProgram,IonImplantView}"; Flags: nowait postinstall skipifsilent

[Code]
{ Only one IonImplantView on a PC. Setup itself replaces an older version in the same folder. The code below removes an older one
  that is somewhere else: in another folder, or installed for all users while this one is for the current user (or the
  other way round). The settings of IonImplantView are not touched. }
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{C3A7D5E2-1F64-4B8A-8E27-90B5D41F6A73}_is1';

function RemoveOther(Root: Integer): String;
var
  Folder, Exe, Version: String;
  Code, I: Integer;
begin
  Result := '';
  if not RegQueryStringValue(Root, UninstallKey, 'Inno Setup: App Path', Folder) then
    Exit;
  if CompareText(RemoveBackslash(Folder), RemoveBackslash(ExpandConstant('{app}'))) = 0 then
    Exit;
  if not RegQueryStringValue(Root, UninstallKey, 'UninstallString', Exe) then
    Exit;
  Exe := RemoveQuotes(Exe);
  if not FileExists(Exe) then
    Exit;
  RegQueryStringValue(Root, UninstallKey, 'DisplayVersion', Version);
  Log('Removing IonImplantView ' + Version + ' in ' + Folder);
  if ShellExec('', Exe, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then
    for I := 1 to 60 do
    begin
      if not FileExists(Exe) then
        Exit;
      Sleep(500);
    end;
  Result := 'IonImplantView ' + Version + ' is still installed in ' + Folder + ' and could not be removed.' + #13#10 + #13#10 +
    'Close IonImplantView, uninstall it in the Windows settings under Apps, then run this setup again.';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := RemoveOther(HKCU);
  if Result = '' then
    Result := RemoveOther(HKLM64);
end;
