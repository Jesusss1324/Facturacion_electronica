"""Reinicio explícito de datos comerciales, con respaldo previo obligatorio."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from django.conf import settings
from .backup import create_backup, verify_backup, _materials

EMPTY_EMISOR = dict.fromkeys(('rnc', 'rnc_raw', 'razon_social', 'nombre_comercial',
    'direccion', 'telefono', 'email', 'actividad', 'autorizacion', 'direccion_linea1',
    'direccion_linea2', 'sublinea', 'sucursal', 'municipio', 'provincia'), '')

MAIN_TABLES = (
    'dgii_mock_logtransaccion', 'dgii_mock_colacontingencia',
    'comprobantes_itemcomprobante', 'comprobantes_comprobante', 'comprobantes_receptor',
    'emisores_certificado', 'emisores_emisor',
    'frontend_data_eventooperacion', 'frontend_data_operacionemision',
    'frontend_data_facturaregistro', 'frontend_data_borradorregistro',
    'frontend_data_clienteregistro', 'frontend_data_eventoregistro',
    'usuarios_intentoacceso', 'django_session', 'django_admin_log',
)
ENTITY_TABLES = ('dgii_mock_auditoriaentidad', 'dgii_mock_recepcionlocal',
    'dgii_mock_rangolocal', 'dgii_mock_contribuyentelocal', 'dgii_mock_intentoaccesoentidad')


def prepare_new_business(backup, password):
    """Requiere ambos servidores detenidos. Conserva usuarios y migraciones."""
    sources = [Path(settings.DATABASES[a]['NAME']).resolve() for a in ('default', 'entidad')]
    if sources[0] == sources[1] or not all(p.is_file() for p in sources):
        raise ValueError('Se requieren las dos bases de esta instalación.')
    # SQLite sólo garantiza commit conjunto entre archivos adjuntos en rollback journal.
    for source in sources:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as check:
            if check.execute('PRAGMA journal_mode').fetchone()[0].lower() != 'delete':
                raise ValueError('Detén los servidores y usa bases en modo DELETE antes de reiniciar el negocio.')
    manifest = create_backup(backup, password)
    verify_backup(backup, password)
    material = _materials()
    retire = []
    for name in material:
        if name.startswith('firma/'):
            retire.append((name, Path(settings.LOCAL_XML_SIGNING_DIR)/name.split('/')[1]))
        elif name.startswith('confianza/'):
            retire.append((name, Path(settings.LOCAL_XML_TRUST_DIR)/name.split('/')[1]))
    private = Path(settings.LOCAL_ENTITY_TOKEN_FILE).resolve().parent
    with tempfile.TemporaryDirectory(prefix='.cambio-negocio-', dir=private) as temporary:
        stage = Path(temporary)
        stage.resolve().relative_to(private)
        stage.chmod(0o700)
        moved = []
        with closing(sqlite3.connect(sources[0], timeout=10)) as db:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('ATTACH DATABASE ? AS autoridad', (str(sources[1]),))
            db.execute('PRAGMA main.secure_delete=ON')
            db.execute('PRAGMA autoridad.secure_delete=ON')
            try:
                db.execute('BEGIN EXCLUSIVE')
                counts = {}
                for schema, tables in (('main', MAIN_TABLES), ('autoridad', ENTITY_TABLES)):
                    for table in tables:
                        exists = db.execute(f'SELECT 1 FROM {schema}.sqlite_master WHERE type=\'table\' AND name=?', (table,)).fetchone()
                        if not exists:
                            continue
                        counts[schema+'.'+table] = db.execute(f'SELECT count(*) FROM {schema}.{table}').fetchone()[0]
                        db.execute(f'DELETE FROM {schema}.{table}')
                        db.execute(f'DELETE FROM {schema}.sqlite_sequence WHERE name=?', (table,))
                db.execute('UPDATE frontend_data_configuracionemisor SET datos=? WHERE clave=\'principal\'',
                           (json.dumps(EMPTY_EMISOR),))
                db.execute('UPDATE frontend_data_secuencialocal SET siguiente=1, limite=9999999999, activa=0, vencimiento=NULL')
                # Mantener las marcas de migración y semilla: nunca recargar el demo.
                db.execute("INSERT OR IGNORE INTO frontend_data_cargainicial(clave,fecha) VALUES('demo-v1',CURRENT_TIMESTAMP)")
                db.execute("UPDATE autoridad.dgii_mock_configuracionentidad SET automatico=0, escenario='normal', demora_segundos=0, rnc_autorizado='', semilla_cargada=1")
                for schema in ('main', 'autoridad'):
                    if db.execute(f'PRAGMA {schema}.foreign_key_check').fetchone():
                        raise ValueError('Quedan referencias entre datos comerciales.')
                    if db.execute(f'PRAGMA {schema}.integrity_check').fetchall() != [('ok',)]:
                        raise ValueError('Falló la integridad de SQLite.')
                for name, path in retire:
                    destination = stage/name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    path.rename(destination)
                    moved.append((path, destination))
                db.commit()
            except BaseException:
                db.rollback()
                for original, retired in reversed(moved):
                    retired.rename(original)
                raise
    return {'respaldo': str(Path(backup).resolve()), 'resumen_anterior': manifest['resumen'],
            'registros_eliminados': counts, 'material_firma_retirado': len(retire),
            'usuarios_conservados': True, 'secuencias': {'31': 1, '32': 1}, 'emision_habilitada': False}
