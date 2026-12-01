from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from django.conf import settings
from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, override_settings

from .backup import (create_backup, decrypt, encrypt, restore_backup, restored_environment,
                     validate_databases, verify_backup)

PREPARE = '''
import django
django.setup()
from datetime import date
from decimal import Decimal
from uuid import uuid4
from django.core.management import call_command
from frontend_data.models import SecuenciaLocal, OperacionEmision, FacturaRegistro
from frontend_data.sqlite_repository import SQLiteRepository
from frontend_data.entities import LineaFactura
from frontend_data.emission import procesar_pendientes
from comprobantes.totales import huella_borrador
from dgii_mock.models import RangoLocal, RecepcionLocal
from dgii_mock.service import recibir, procesar_recepciones, respuesta
from dgii_mock.security import token
call_command('migrate', interactive=False, verbosity=0)
call_command('migrate', database='entidad', interactive=False, verbosity=0)
expiry=date(date.today().year+1,12,31)
SecuenciaLocal.objects.update(vencimiento=expiry)
RangoLocal.objects.update(vencimiento=expiry)
call_command('crear_certificado_desarrollo', confiar_en_entidad=True, verbosity=0)
token(create=True)
repo=SQLiteRepository()
for tipo, cliente in [('31',1),('32',2)]:
    b=repo.create_borrador(tipo,cliente)
    repo.update_borrador(b.id,fecha_emision=date.today())
    repo.guardar_linea(b.id,LineaFactura(uuid4(),'servicio','Documento recuperable','','Servicio',Decimal(1),Decimal(100),Decimal(0)),0)
    h=huella_borrador(repo.get_borrador(b.id))
    repo.guardar_totales(b.id,h,recalcular=True)
    f=repo.emitir_factura(b.id,h)
    if tipo=='31':
        procesar_pendientes()
        op=OperacionEmision.objects.get(factura_id=f.id)
        data,status=recibir(op.xml.encode())
        assert status==202
        procesar_recepciones()
        receipt=RecepcionLocal.objects.get()
        op.estado='validado_con_firma';op.resultado_entidad=respuesta(receipt);op.save()
        FacturaRegistro.objects.filter(pk=f.id).update(track_id=str(receipt.track_id),estado='firmado_local')
'''


class BackupTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        temporary = Path(settings.BASE_DIR) / 'tmp'
        temporary.mkdir(exist_ok=True)
        cls.fixture_dir = tempfile.TemporaryDirectory(prefix='backup-fixture-', dir=temporary)
        cls.addClassCleanup(cls.fixture_dir.cleanup)
        cls.fixture = Path(cls.fixture_dir.name)
        env = dict(os.environ, DJANGO_SETTINGS_MODULE='facturacion_ecf.settings',
            FACTURACION_DB=str(cls.fixture/'facturacion.sqlite3'), ENTIDAD_DB=str(cls.fixture/'entidad.sqlite3'),
            LOCAL_ENTITY_TOKEN_FILE=str(cls.fixture/'entidad-api.key'), LOCAL_XML_SIGNING_DIR=str(cls.fixture/'firma'),
            LOCAL_XML_TRUST_DIR=str(cls.fixture/'confianza'))
        result = subprocess.run([sys.executable, '-c', PREPARE], cwd=settings.BASE_DIR, env=env,
            capture_output=True, text=True, encoding='utf-8', timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if result.returncode:
            raise AssertionError(result.stderr)

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='backup-test-', dir=Path(settings.BASE_DIR)/'tmp')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root/'origen'
        shutil.copytree(self.fixture, self.source)
        databases = deepcopy(settings.DATABASES)
        for alias, name in (('default','facturacion.sqlite3'), ('entidad','entidad.sqlite3')):
            databases[alias]['NAME'] = self.source/name
        self.override = override_settings(DATABASES=databases, LOCAL_ENTITY_TOKEN_FILE=self.source/'entidad-api.key',
            LOCAL_XML_SIGNING_DIR=self.source/'firma', LOCAL_XML_TRUST_DIR=self.source/'confianza')
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.password = b'clave-de-recuperacion-exclusiva-para-pruebas'
        self.archive = self.root/'copia.ecfbak'

    def modify(self, database, sql):
        with closing(sqlite3.connect(self.source/database)) as con:
            con.execute(sql)
            con.commit()

    def test_encrypted_roundtrip_preserves_bases_keys_documents_and_counters(self):
        before = {n: sha256((self.source/n).read_bytes()).hexdigest() for n in ('facturacion.sqlite3','entidad.sqlite3')}
        created = create_backup(self.archive,self.password)
        self.assertEqual(created['resumen']['facturas'],130)
        self.assertEqual(created['resumen']['operaciones'],2)
        self.assertEqual(created['resumen']['recepciones'],1)
        raw = self.archive.read_bytes()
        for private in (b'SQLite format 3', b'BEGIN ENCRYPTED PRIVATE KEY', (self.source/'entidad-api.key').read_bytes()):
            self.assertNotIn(private,raw)
        self.assertEqual(verify_backup(self.archive,self.password),created)
        target=self.root/'recuperada'
        self.assertEqual(restore_backup(self.archive,target,self.password),created)
        self.assertEqual(validate_databases(target),created['resumen'])
        for name in created['archivos']:
            self.assertEqual(sha256((target/name).read_bytes()).hexdigest(),created['archivos'][name]['sha256'])
        self.assertEqual(before,{n:sha256((self.source/n).read_bytes()).hexdigest() for n in before})
        env=restored_environment(target,9020,9021)
        self.assertEqual(env['FACTURACION_DB'],str(target/'facturacion.sqlite3'))
        self.assertEqual(env['LOCAL_ENTITY_URL'],'http://127.0.0.1:9021')

    def test_wrong_password_and_corruption_leave_no_destination(self):
        create_backup(self.archive,self.password)
        target=self.root/'recuperada'
        with self.assertRaises(ValueError):
            restore_backup(self.archive,target,b'otra-clave-de-recuperacion')
        self.assertFalse(target.exists())
        raw=self.archive.read_bytes()
        self.archive.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        with self.assertRaises(ValueError):
            restore_backup(self.archive,target,self.password)
        self.assertFalse(target.exists())

    def test_existing_archive_and_installation_are_never_overwritten(self):
        create_backup(self.archive,self.password)
        original=self.archive.read_bytes()
        with self.assertRaises(ValueError):
            create_backup(self.archive,self.password)
        self.assertEqual(self.archive.read_bytes(),original)
        with self.assertRaises(ValueError):
            restore_backup(self.archive,self.source,self.password)
        self.assertTrue((self.source/'facturacion.sqlite3').exists())

    def test_reused_sequence_counter_is_rejected_without_repairing_source(self):
        self.modify('facturacion.sqlite3',"UPDATE frontend_data_secuencialocal SET siguiente=1 WHERE tipo_ecf='31'")
        with self.assertRaisesRegex(ValueError,'reutilizar'):
            create_backup(self.archive,self.password)
        self.assertFalse(self.archive.exists())
        with closing(sqlite3.connect(self.source/'facturacion.sqlite3')) as con:
            self.assertEqual(con.execute("SELECT siguiente FROM frontend_data_secuencialocal WHERE tipo_ecf='31'").fetchone()[0],1)

    def test_changed_xml_is_rejected(self):
        self.modify('facturacion.sqlite3',"UPDATE frontend_data_operacionemision SET xml=xml || 'alterado' WHERE xml != ''")
        with self.assertRaisesRegex(ValueError,'Huella'):
            create_backup(self.archive,self.password)
        self.assertFalse(self.archive.exists())

    def test_unapplied_database_migration_is_rejected(self):
        self.modify('facturacion.sqlite3', "DELETE FROM django_migrations WHERE app='frontend_data' AND name LIKE '0011%'")
        with self.assertRaisesRegex(ValueError, 'migraciones'):
            create_backup(self.archive, self.password)
        self.assertFalse(self.archive.exists())

    def test_entity_does_not_require_migrations_for_tables_routed_to_main(self):
        self.modify('entidad.sqlite3', "DELETE FROM django_migrations WHERE app='frontend_data'")
        created = create_backup(self.archive, self.password)
        self.assertEqual(verify_backup(self.archive, self.password), created)

    def test_failed_restore_write_removes_its_partial_destination(self):
        create_backup(self.archive, self.password)
        target = self.root/'incompleta'
        original_open = Path.open
        def fail(path, *args, **kwargs):
            if path == target/'entidad.sqlite3':
                raise OSError('Disco no disponible durante la restauración')
            return original_open(path, *args, **kwargs)
        with patch.object(Path, 'open', fail), self.assertRaises(OSError):
            restore_backup(self.archive, target, self.password)
        self.assertFalse(target.exists())
        self.assertTrue((self.source/'facturacion.sqlite3').exists())

    def test_launcher_refuses_busy_ports_without_starting_servers(self):
        create_backup(self.archive, self.password)
        target = self.root/'recuperada'
        restore_backup(self.archive, target, self.password)
        module = 'frontend_data.management.commands.iniciar_instalacion'
        with patch(module+'.socket.socket') as sock, patch(module+'.subprocess.Popen') as spawn:
            sock.return_value.__enter__.return_value.bind.side_effect = OSError('Puerto ocupado')
            with self.assertRaisesRegex(CommandError, 'Puerto ocupado'):
                call_command('iniciar_instalacion', directorio=str(target), stdout=StringIO())
            spawn.assert_not_called()

    def test_missing_track_receipt_is_rejected(self):
        self.modify('entidad.sqlite3','DELETE FROM dgii_mock_auditoriaentidad')
        self.modify('entidad.sqlite3','DELETE FROM dgii_mock_recepcionlocal')
        with self.assertRaisesRegex(ValueError,'TrackId'):
            create_backup(self.archive,self.password)

    def test_wrong_private_key_password_and_partial_material_are_rejected(self):
        path=self.source/'firma'/'clave.password'
        path.write_bytes(b'contrasena-incorrecta')
        with self.assertRaisesRegex(ValueError,'no corresponden'):
            create_backup(self.archive,self.password)
        path.unlink()
        with self.assertRaisesRegex(ValueError,'incompleto'):
            create_backup(self.archive,self.password)
        self.assertFalse(self.archive.exists())

    def test_archive_paths_and_schema_version_are_validated_before_restoring(self):
        create_backup(self.archive,self.password)
        with ZipFile(BytesIO(decrypt(self.archive.read_bytes(),self.password))) as original:
            files={name:original.read(name) for name in original.namelist()}
        for kind in ('path','version','missing'):
            payload=dict(files)
            if kind=='path': payload['../fuera.txt']=b'no'
            elif kind=='missing': payload.pop('entidad.sqlite3')
            else:
                manifest=json.loads(payload['manifiesto.json'])
                manifest['migraciones_sha256']='0'*64
                payload['manifiesto.json']=json.dumps(manifest).encode()
            stream=BytesIO()
            with ZipFile(stream,'w',ZIP_DEFLATED) as zipfile:
                for name,raw in payload.items(): zipfile.writestr(name,raw)
            self.archive.write_bytes(encrypt(stream.getvalue(),self.password))
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                restore_backup(self.archive,self.root/'destino',self.password)
            self.assertFalse((self.root/'destino').exists())
            self.assertFalse((self.root/'fuera.txt').exists())

    def test_busy_writer_does_not_publish_partial_archive(self):
        with closing(sqlite3.connect(self.source/'facturacion.sqlite3')) as con:
            con.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError):
                create_backup(self.archive,self.password,lock_timeout=.05)
        self.assertFalse(self.archive.exists())
        self.assertEqual(list(self.source.glob('.respaldo-*')),[])

    def test_old_backup_cannot_roll_back_counters_known_by_current_installation(self):
        create_backup(self.archive,self.password)
        self.modify('facturacion.sqlite3',"UPDATE frontend_data_secuencialocal SET siguiente=siguiente+1 WHERE tipo_ecf='31'")
        self.assertTrue(verify_backup(self.archive,self.password))
        with self.assertRaisesRegex(ValueError,'contadores conocidos'):
            restore_backup(self.archive,self.root/'atrasada',self.password)
        self.assertFalse((self.root/'atrasada').exists())

    def test_changing_credentials_during_snapshot_does_not_publish_archive(self):
        from .backup import _materials
        first=_materials()
        with patch('frontend_data.backup._materials',side_effect=[first,{**first,'entidad-api.key':b'otro-token-que-cambio-durante-la-copia'}]):
            with self.assertRaisesRegex(ValueError,'Cambió'):
                create_backup(self.archive,self.password)
        self.assertFalse(self.archive.exists())

    def test_management_commands_do_not_print_recovery_key(self):
        keyfile=self.root/'recuperacion.key'
        out=StringIO()
        call_command('generar_clave_respaldo',archivo=str(keyfile),stdout=out)
        secret=keyfile.read_text()
        self.assertNotIn(secret,out.getvalue())
        call_command('respaldar_instalacion',salida=str(self.archive),clave_archivo=str(keyfile),stdout=out)
        call_command('verificar_respaldo',archivo=str(self.archive),clave_archivo=str(keyfile),stdout=out)
        call_command('restaurar_instalacion',archivo=str(self.archive),destino=str(self.root/'restaurada'),clave_archivo=str(keyfile),stdout=out)
        self.assertNotIn(secret,out.getvalue())
        with self.assertRaises(CommandError):
            call_command('generar_clave_respaldo',archivo=str(keyfile),stdout=out)
