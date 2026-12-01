"""Empaca el EXE verificado en un instalador por usuario con accesos directos."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def compiler_path():
    candidates = [os.environ.get('INNO_ISCC', ''), shutil.which('ISCC.exe') or '',
        str(ROOT / 'build/installer-tools/inno-7.1.1/ISCC.exe'),
        r'C:\Program Files\Inno Setup 7\ISCC.exe']
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    raise SystemExit('Falta el compilador Inno Setup. Ejecuta scripts/prepare_installer_tools.ps1 o define INNO_ISCC.')


def build(*, app_version='1.2.0', output=None, identifier=None, shortcut=None, install_dir=None):
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:\.\d+)?', app_version):
        raise ValueError('Indica una versión numérica, por ejemplo 1.0.0.')
    exe = ROOT / 'dist/Facturacion.exe'
    metadata = json.loads((ROOT / 'dist/compilacion.json').read_text(encoding='utf-8'))
    digest = sha256(exe.read_bytes()).hexdigest()
    if metadata['sha256'] != digest:
        raise ValueError('El ejecutable no coincide con la compilación registrada.')
    compiler = compiler_path()
    output = Path(output).resolve() if output else ROOT / 'dist'
    output.mkdir(parents=True, exist_ok=True)
    options = {'ProjectRoot':str(ROOT), 'AppVersion':app_version, 'BuildOutputDir':str(output)}
    for name, value in [('AppIdentifier', identifier), ('ShortcutName', shortcut), ('DefaultInstallDir', install_dir)]:
        if value:
            options[name] = str(value)
    command = [str(compiler), '/Qp', *[f'/D{k}={v}' for k,v in options.items()], str(ROOT / 'packaging/installer/Facturacion.iss')]
    subprocess.run(command, check=True, cwd=ROOT)
    installer = output / 'InstalarFacturacion.exe'
    manifest = {'creado_utc':datetime.now(timezone.utc).isoformat(), 'version':app_version,
        'archivo':installer.name, 'bytes':installer.stat().st_size,
        'sha256':sha256(installer.read_bytes()).hexdigest(), 'ejecutable_sha256':digest,
        'compilador':str(compiler), 'por_usuario':True, 'idioma':'español',
        'accesos_directos':['escritorio','menú Inicio'], 'conserva_datos_al_desinstalar':True}
    (output / 'instalador.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Instalador listo: {installer} ({installer.stat().st_size/1024/1024:.1f} MB)', flush=True)
    return installer


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--version',default='1.2.0')
    args=parser.parse_args()
    build(app_version=args.version)
