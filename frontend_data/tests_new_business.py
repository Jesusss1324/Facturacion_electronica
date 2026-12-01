from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch
from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.core.management import call_command, CommandError
from .backup import verify_backup
from .new_business import prepare_new_business
from .tests_backup import PREPARE


class NuevoNegocioTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        root=Path(settings.BASE_DIR)/'tmp'
        root.mkdir(exist_ok=True)
        cls.fixture_dir=tempfile.TemporaryDirectory(prefix='nuevo-negocio-fixture-',dir=root)
        cls.addClassCleanup(cls.fixture_dir.cleanup)
        cls.fixture=Path(cls.fixture_dir.name)
        cls.env=dict(os.environ,DJANGO_SETTINGS_MODULE='facturacion_ecf.settings',
            FACTURACION_DB=str(cls.fixture/'facturacion.sqlite3'),ENTIDAD_DB=str(cls.fixture/'entidad.sqlite3'),
            LOCAL_ENTITY_TOKEN_FILE=str(cls.fixture/'entidad-api.key'),LOCAL_XML_SIGNING_DIR=str(cls.fixture/'firma'),
            LOCAL_XML_TRUST_DIR=str(cls.fixture/'confianza'))
        setup=PREPARE+'''\nfrom usuarios.models import Usuario
Usuario.objects.create_user('administrador-conservado',password='Clave-privada!2839',rol='admin')
'''
        cls.run_python(setup,cls.env)

    @staticmethod
    def run_python(code,env):
        result=subprocess.run([sys.executable,'-c',code],cwd=settings.BASE_DIR,env=env,
            capture_output=True,text=True,encoding='utf-8',timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        if result.returncode:
            raise AssertionError(result.stderr)

    def setUp(self):
        directory=tempfile.TemporaryDirectory(prefix='nuevo-negocio-test-',dir=Path(settings.BASE_DIR)/'tmp')
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        self.source=self.root/'origen'
        shutil.copytree(self.fixture,self.source)
        databases=deepcopy(settings.DATABASES)
        for alias,name in (('default','facturacion.sqlite3'),('entidad','entidad.sqlite3')):
            databases[alias]['NAME']=self.source/name
        override=override_settings(DATABASES=databases,LOCAL_ENTITY_TOKEN_FILE=self.source/'entidad-api.key',
            LOCAL_XML_SIGNING_DIR=self.source/'firma',LOCAL_XML_TRUST_DIR=self.source/'confianza')
        override.enable()
        self.addCleanup(override.disable)
        self.backup=self.root/'antes.ecfbak'
        self.password=b'Recuperacion-exclusiva-de-prueba!2938'

    def scalar(self,name,query):
        with closing(sqlite3.connect(self.source/name)) as db:
            return db.execute(query).fetchone()[0]

    def test_reset_clears_both_databases_preserves_admin_and_prevents_reseeding(self):
        result=prepare_new_business(self.backup,self.password)
        self.assertEqual(result['resumen_anterior']['facturas'],130)
        self.assertEqual(verify_backup(self.backup,self.password)['resumen']['operaciones'],2)
        for name,tables in (('facturacion.sqlite3',('frontend_data_facturaregistro','frontend_data_borradorregistro',
            'frontend_data_clienteregistro','frontend_data_operacionemision','frontend_data_eventoregistro')),
            ('entidad.sqlite3',('dgii_mock_recepcionlocal','dgii_mock_contribuyentelocal','dgii_mock_rangolocal','dgii_mock_auditoriaentidad'))):
            for table in tables:
                self.assertEqual(self.scalar(name,f'SELECT count(*) FROM {table}'),0)
            self.assertEqual(self.scalar(name,'PRAGMA integrity_check'),'ok')
        self.assertEqual(self.scalar('facturacion.sqlite3','SELECT count(*) FROM usuarios_usuario'),1)
        config=json.loads(self.scalar('facturacion.sqlite3','SELECT datos FROM frontend_data_configuracionemisor'))
        self.assertTrue(all(value=='' for value in config.values()))
        self.assertEqual(self.scalar('facturacion.sqlite3','SELECT min(siguiente) FROM frontend_data_secuencialocal'),1)
        self.assertEqual(self.scalar('facturacion.sqlite3','SELECT sum(activa) FROM frontend_data_secuencialocal'),0)
        self.assertEqual(list((self.source/'firma').glob('*')),[])
        self.assertEqual(list((self.source/'confianza').glob('*')),[])
        env=dict(self.env,FACTURACION_DB=str(self.source/'facturacion.sqlite3'),ENTIDAD_DB=str(self.source/'entidad.sqlite3'),
            LOCAL_ENTITY_TOKEN_FILE=str(self.source/'entidad-api.key'))
        self.run_python("import django; django.setup(); from django.core.management import call_command; call_command('migrate',verbosity=0); call_command('migrate',database='entidad',verbosity=0); call_command('cargar_demo')",env)
        self.assertEqual(self.scalar('facturacion.sqlite3','SELECT count(*) FROM frontend_data_clienteregistro'),0)
        self.assertEqual(self.scalar('entidad.sqlite3','SELECT count(*) FROM dgii_mock_contribuyentelocal'),0)

    def test_failed_material_retirement_rolls_back_databases_and_files(self):
        original=Path.rename
        def fail(path,target):
            if path.name=='certificado.pem':
                raise OSError('Fallo simulado al retirar certificado')
            return original(path,target)
        with patch.object(Path,'rename',fail),self.assertRaises(OSError):
            prepare_new_business(self.backup,self.password)
        self.assertEqual(self.scalar('facturacion.sqlite3','SELECT count(*) FROM frontend_data_facturaregistro'),130)
        self.assertEqual(self.scalar('entidad.sqlite3','SELECT count(*) FROM dgii_mock_recepcionlocal'),1)
        self.assertTrue((self.source/'firma'/'clave.pem').exists())
        self.assertTrue((self.source/'firma'/'certificado.pem').exists())

    def test_invalid_confirmation_never_changes_data(self):
        with self.assertRaises(CommandError):
            call_command('preparar_negocio_nuevo',confirmar='NO',respaldo=str(self.backup))
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.scalar('facturacion.sqlite3','SELECT count(*) FROM frontend_data_facturaregistro'),130)
