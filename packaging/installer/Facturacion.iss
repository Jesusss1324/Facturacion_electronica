; Compilar con scripts/build_installer.py. El programa y los datos tienen rutas separadas.
#ifndef AppVersion
  #define AppVersion "1.2.0"
#endif
#ifndef ProjectRoot
  #define ProjectRoot "..\.."
#endif
#ifndef AppIdentifier
  #define AppIdentifier "FacturacionElectronica.Desktop"
#endif
#ifndef ShortcutName
  #define ShortcutName "Facturación Electrónica"
#endif
#ifndef DefaultInstallDir
  #define DefaultInstallDir "{localappdata}\Programs\FacturacionElectronica"
#endif
#ifndef OutputFile
  #define OutputFile "InstalarFacturacion"
#endif
#ifndef BuildOutputDir
  #define BuildOutputDir "..\..\dist"
#endif

[Setup]
AppId={#AppIdentifier}
AppName=Facturación Electrónica
AppVersion={#AppVersion}
AppVerName=Facturación Electrónica {#AppVersion}
VersionInfoVersion={#AppVersion}
DefaultDirName={#DefaultInstallDir}
DefaultGroupName={#ShortcutName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableDirPage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupArchitecture=x64
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputDir={#BuildOutputDir}
OutputBaseFilename={#OutputFile}
UninstallDisplayIcon={app}\Facturacion.exe
UninstallDisplayName=Facturación Electrónica
AppMutex=Local\FacturacionElectronica.Desktop
SetupMutex=Local\{#AppIdentifier}.Setup
CloseApplications=no
RestartApplications=no
ChangesAssociations=no
InfoBeforeFile={#ProjectRoot}\packaging\installer\Antes de instalar.txt
InfoAfterFile={#ProjectRoot}\packaging\installer\Guia de inicio.txt
AllowRootDirectory=no
AllowNetworkDrive=no
AllowUNCPath=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Messages]
WelcomeLabel2=Este asistente instalará Facturación Electrónica en tu equipo.%n%nIncluye el sistema completo, con simulación interna preconfigurada. No necesitas instalar Python ni descargar componentes adicionales.%n%nCierra el programa antes de actualizarlo. Los datos se conservan por separado.
FinishedLabel=La instalación ha finalizado. Puedes abrir el programa desde el acceso directo del escritorio o el menú Inicio.
ConfirmUninstall=¿Deseas desinstalar el programa Facturación Electrónica?%n%nLas bases de datos, usuarios, certificados y respaldos se conservarán en tu carpeta de datos.

[Files]
Source: "{#ProjectRoot}\dist\Facturacion.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\dist\compilacion.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\packaging\installer\Guia de inicio.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\{#ShortcutName}"; Filename: "{app}\Facturacion.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\{#ShortcutName}"; Filename: "{app}\Facturacion.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Facturacion.exe"; Description: "Abrir Facturación Electrónica"; Flags: nowait postinstall skipifsilent

; No usar UninstallDelete sobre carpetas de datos ni copiar allí bases o certificados.
