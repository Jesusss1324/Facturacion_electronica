"""Recoger Django sin el escaneo automático de db.* del hook predeterminado.

Ese escaneo incluiría la base de trabajo junto al código de manage.py.
Sólo la semilla vacía creada expresamente por build_windows.py puede empacarse.
"""
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

APPS = ('admin', 'auth', 'contenttypes', 'messages', 'sessions', 'staticfiles')


def needed(name):
    if name.startswith('django.contrib.'):
        return name.split('.')[2] in APPS
    if name.startswith('django.conf.locale.'):
        return name.split('.')[3] in ('es', 'en', 'es_DO')
    if name.startswith('django.db.backends.'):
        return name.split('.')[3] in ('base', 'sqlite3', 'utils', 'ddl_references', 'signals')
    return not name.startswith('django.test')


hiddenimports = collect_submodules('django', filter=needed, on_error='ignore')
binaries = []
includes = ['forms/templates/**', 'views/templates/**', 'conf/locale/es/**', 'conf/locale/en/**']
for app in APPS:
    includes += [f'contrib/{app}/templates/**', f'contrib/{app}/static/**',
                 f'contrib/{app}/locale/es/**', f'contrib/{app}/locale/en/**',
                 f'contrib/{app}/migrations/*.py']
# Además de plantillas y estáticos, Django requiere recursos como su diccionario
# de contraseñas frecuentes. Conservar todos los datos ajenos a los idiomas;
# después añadir las traducciones seleccionadas y las fuentes de migraciones.
datas = collect_data_files('django', excludes=['**/locale/**'])
datas += collect_data_files('django', include_py_files=True, includes=includes)
