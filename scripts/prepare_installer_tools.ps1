# Descarga y prepara el compilador oficial en modo portable, sólo bajo build/.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$toolRoot = Join-Path $projectRoot 'build\installer-tools'
$compilerRoot = Join-Path $toolRoot 'inno-7.1.1'
New-Item -ItemType Directory -Path $toolRoot -Force | Out-Null
$download = Join-Path $toolRoot 'innosetup-7.1.1-x64.exe'
$signatureFile = "$download.issig"
$baseUrl = 'https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe'
Invoke-WebRequest -Uri $baseUrl -OutFile $download
Invoke-WebRequest -Uri "$baseUrl.issig" -OutFile $signatureFile
$signatureText = Get-Content -LiteralPath $signatureFile -Raw
$hashMatch = [regex]::Match($signatureText, '(?m)^file-hash ([0-9a-fA-F]{64})\s*$')
if (-not $hashMatch.Success) { throw 'No se pudo leer la huella oficial del compilador.' }
$actualHash = (Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash
if ($actualHash -ne $hashMatch.Groups[1].Value) { throw 'La descarga del compilador no coincide con su huella oficial.' }
$authenticode = Get-AuthenticodeSignature -LiteralPath $download
if ($authenticode.Status -ne 'Valid' -or $authenticode.SignerCertificate.Subject -notmatch 'Pyrsys') {
    throw "No se validó la firma del compilador: $($authenticode.Status)."
}
$installArgs = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', '/PORTABLE=1', '/NOICONS', "/DIR=`"$compilerRoot`"")
$toolProcess = Start-Process -FilePath $download -ArgumentList $installArgs -WindowStyle Hidden -PassThru -Wait
if ($toolProcess.ExitCode -ne 0) { throw "Falló la preparación del compilador: $($toolProcess.ExitCode)" }
$compiler = Join-Path $compilerRoot 'ISCC.exe'
if (-not (Test-Path -LiteralPath $compiler)) { throw 'No se encontró ISCC.exe después de la preparación.' }
Write-Output "Compilador portable preparado: $compiler"
Write-Output "SHA256 del instalador oficial: $actualHash"
