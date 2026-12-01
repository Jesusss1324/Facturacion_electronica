"""Construye un solo EXE con bases vacías generadas en una instalación desechable."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def prepare_resources():
    from desktop.bootstrap import configure_environment
    build = ROOT / 'build' / 'desktop'
    build.mkdir(parents=True, exist_ok=True)
    resources = build / 'resources'
    seeds = resources / 'desktop_seed'
    seeds.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='semilla-', dir=build) as temp:
        root = configure_environment(temp)
        import django
        django.setup()
        from django.conf import settings
        from django.core.management import call_command
        from django.db import connections
        from dgii_mock.security import token
        from frontend_data.new_business import prepare_new_business, MAIN_TABLES, ENTITY_TABLES
        call_command('migrate', interactive=False, verbosity=0)
        call_command('migrate', database='entidad', interactive=False, verbosity=0)
        token(create=True)
        # Se limpia exclusivamente la instalación temporal recién creada, con el
        # procedimiento existente y su respaldo previo. Nada se lee del negocio real.
        prepare_new_business(root / 'temporal.ecfbak', secrets.token_urlsafe(48))
        connections.close_all()
        for alias, filename, tables in [('default', 'facturacion.sqlite3', MAIN_TABLES),
                                        ('entidad', 'entidad.sqlite3', ENTITY_TABLES)]:
            source = Path(settings.DATABASES[alias]['NAME'])
            with closing(sqlite3.connect(source)) as con:
                for table in tables:
                    assert con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0, table
                if alias == 'default':
                    assert con.execute('SELECT COUNT(*) FROM usuarios_usuario').fetchone()[0] == 0
                    assert con.execute('SELECT COUNT(*) FROM frontend_data_secuencialocal WHERE activa=1 OR siguiente!=1').fetchone()[0] == 0
                else:
                    assert con.execute('SELECT COUNT(*) FROM dgii_mock_administradorentidad').fetchone()[0] == 0
                con.execute('VACUUM')
            shutil.copyfile(source, seeds / filename)
        settings.STATIC_ROOT = resources / 'desktop_static'
        call_command('collectstatic', interactive=False, verbosity=0, clear=True)
    return resources


def main():
    if os.name != 'nt':
        raise SystemExit('El ejecutable Windows debe compilarse en Windows.')
    # Una comparación de huellas demuestra que la construcción no modifica el negocio.
    originals = {p: sha256(p.read_bytes()).hexdigest() for p in (ROOT / 'db.sqlite3', ROOT / 'entidad.sqlite3') if p.exists()}
    resources = prepare_resources()
    result = subprocess.run([sys.executable, '-m', 'PyInstaller', '--clean', '--noconfirm', str(ROOT / 'Facturacion.spec')], cwd=ROOT)
    for path, digest in originals.items():
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError('Una base de trabajo cambió durante la compilación; revisa si había otro servidor abierto.')
    if result.returncode:
        raise SystemExit(result.returncode)
    exe = ROOT / 'dist' / 'Facturacion.exe'
    metadata = {'creado_utc': datetime.now(timezone.utc).isoformat(), 'python': platform.python_version(),
        'plataforma': platform.platform(), 'formato': 'onefile-windowed', 'archivo': exe.name,
        'bytes': exe.stat().st_size, 'sha256': sha256(exe.read_bytes()).hexdigest(),
        'dependencias': {name: version(name) for name in ('Django', 'PyInstaller', 'waitress', 'whitenoise', 'reportlab', 'lxml', 'signxml', 'cryptography')},
        'semillas': {p.name: sha256(p.read_bytes()).hexdigest() for p in (resources / 'desktop_seed').iterdir()}}
    (ROOT / 'dist' / 'compilacion.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print(f'Listo: {exe} ({exe.stat().st_size / 1024 / 1024:.1f} MB)', flush=True)


if __name__ == '__main__':
    main()
