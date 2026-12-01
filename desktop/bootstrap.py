"""Rutas privadas e inicialización, independientes de la carpeta del ejecutable."""
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import shutil
import sys

DB_NAMES = ('facturacion.sqlite3', 'entidad.sqlite3')


def resource_root():
    base = Path(__file__).resolve().parents[1]
    return base if getattr(sys, 'frozen', False) else base / 'build' / 'desktop' / 'resources'


def default_directory():
    base = os.environ.get('LOCALAPPDATA')
    return (Path(base) if base else Path.home() / '.local' / 'share') / 'FacturacionElectronica'


def configure_environment(directory, app_port=8000, entity_port=8001, *, entity=False):
    root = Path(directory).resolve()
    if not 1024 <= app_port <= 65535 or not 1024 <= entity_port <= 65535 or app_port == entity_port:
        raise ValueError('Se requieren dos puertos diferentes entre 1024 y 65535.')
    root.mkdir(parents=True, exist_ok=True)
    # El entorno heredado no debe redirigir la aplicación hacia las bases de desarrollo.
    os.environ.update(
        FACTURACION_DESKTOP_DIR=str(root),
        FACTURACION_DB=str(root / DB_NAMES[0]), ENTIDAD_DB=str(root / DB_NAMES[1]),
        LOCAL_ENTITY_TOKEN_FILE=str(root / 'entidad-api.key'),
        LOCAL_XML_SIGNING_DIR=str(root / 'firma'), LOCAL_XML_TRUST_DIR=str(root / 'confianza'),
        LOCAL_ENTITY_URL=f'http://127.0.0.1:{entity_port}',
        LOCAL_VERIFICATION_BASE_URL=f'http://127.0.0.1:{app_port}',
        DJANGO_SETTINGS_MODULE='facturacion_ecf.desktop_entity_settings' if entity else 'facturacion_ecf.desktop_settings',
    )
    os.environ.pop('RUN_MAIN', None)
    os.environ.pop('DJANGO_SECRET_KEY', None)
    os.environ.pop('FACTURACION_STATIC_ROOT', None)
    # Mantener las sesiones y la configuración de un respaldo restaurado.
    restored = root / 'instalacion.json'
    if restored.is_file():
        config = json.loads(restored.read_text(encoding='utf-8'))
        os.environ['DJANGO_SECRET_KEY'] = config['configuracion_original']['SECRET_KEY']
    return root


def setup_logging(root, name):
    logs = Path(root) / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    # Usar un archivo real también evita que Windows trate NUL como una terminal
    # y que Django intente detectar colores en un ejecutable sin consola.
    output = open(logs / f'{name}-salida.log', 'a', encoding='utf-8', buffering=1)
    sys.stdout = sys.stderr = output
    handler = RotatingFileHandler(logs / f'{name}.log', maxBytes=2_000_000, backupCount=3, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True,
                        format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    return logs / f'{name}.log'


def initialize_databases(root):
    """Sólo copia plantillas nuevas; nunca sustituye una base existente."""
    root = Path(root)
    present = [(root / name).is_file() for name in DB_NAMES]
    if all(present):
        return
    if any(present):
        raise ValueError('Falta una de las dos bases. Recupera el respaldo completo; no se sobrescribe la base existente.')
    seeds = resource_root() / 'desktop_seed'
    if not all((seeds / name).is_file() for name in DB_NAMES):
        raise ValueError('Faltan las plantillas de instalación. Ejecuta scripts/build_windows.py antes de usar el lanzador.')
    created = []
    try:
        for name in DB_NAMES:
            path = root / name
            with path.open('xb') as output, (seeds / name).open('rb') as source:
                created.append(path)
                shutil.copyfileobj(source, output)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
