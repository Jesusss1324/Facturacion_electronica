# Ejecutar mediante scripts/build_windows.py; salida: un único Facturacion.exe.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH)
resources = root / 'build' / 'desktop' / 'resources'
apps = ['facturacion_ecf', 'frontend_data', 'usuarios', 'clientes', 'emisores', 'comprobantes', 'bitacora', 'core', 'dgii_mock', 'desktop']

def runtime_module(name):
    return not any(part.startswith('test') or part in ('e2e_support', 'fixtures', 'pdf_testing', 'signature_testing', 'diagnostic_settings')
                   for part in name.split('.'))

datas = [(str(root / 'templates'), 'templates'),
         (str(resources / 'desktop_static'), 'desktop_static'),
         (str(resources / 'desktop_seed'), 'desktop_seed')]
hiddenimports = ['tkinter', 'tkinter.ttk', 'tkinter.messagebox', 'waitress', 'whitenoise']
for app in apps:
    hiddenimports += collect_submodules(app, filter=runtime_module)
    datas += collect_data_files(app, include_py_files=True, includes=['templates/**', 'schemas/**', 'migrations/**', 'fixtures/**'])
datas += collect_data_files('signxml')
hiddenimports += collect_submodules('reportlab.graphics.barcode')
hiddenimports += collect_submodules('reportlab.pdfbase')
datas += collect_data_files('reportlab', includes=['fonts/**'])

a = Analysis([str(root / 'launcher.py')], pathex=[str(root)], binaries=[], datas=datas,
    hiddenimports=hiddenimports, hookspath=[str(root / 'packaging' / 'hooks')],
    excludes=['IPython', 'matplotlib', 'pytest', 'pypdfium2', 'zxingcpp', 'pypdf', 'numpy',
              'django.test', 'django.contrib.gis', 'django.db.backends.mysql',
              'django.db.backends.oracle', 'django.db.backends.postgresql'], noarchive=False)
# Defensa adicional: jamás incluir bases de trabajo, respaldos ni material privado.
for destination, source, kind in a.datas:
    source_path = Path(source).resolve()
    private_suffix = source_path.suffix.lower() in ('.sqlite3', '.ecfbak', '.key', '.password')
    project_certificate = (source_path.suffix.lower() == '.pem' and source_path.is_relative_to(root)
                           and not source_path.is_relative_to(root / '.venv'))
    if private_suffix or project_certificate:
        if not source_path.is_relative_to((resources / 'desktop_seed').resolve()):
            raise RuntimeError(f'Archivo privado detectado durante el empaquetado: {destination}')

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='Facturacion', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          disable_windowed_traceback=False)
