"""Comprobaciones de aislamiento e instancia única sin tocar las bases del negocio."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from .bootstrap import initialize_databases
from .service import ControlApplication
from .supervisor import InstallationLock


class IsolationTests(unittest.TestCase):
    def test_seed_is_copied_once_and_existing_databases_are_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seed = root / 'resources' / 'desktop_seed'
            seed.mkdir(parents=True)
            for name in ('facturacion.sqlite3', 'entidad.sqlite3'):
                (seed / name).write_bytes(b'plantilla')
            target = root / 'instalacion'
            target.mkdir()
            with patch('desktop.bootstrap.resource_root', return_value=seed.parent):
                initialize_databases(target)
                (target / 'facturacion.sqlite3').write_bytes(b'negocio')
                initialize_databases(target)
            self.assertEqual((target / 'facturacion.sqlite3').read_bytes(), b'negocio')

    def test_missing_database_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'facturacion.sqlite3').write_bytes(b'conservar')
            with self.assertRaises(ValueError):
                initialize_databases(root)
            self.assertEqual((root / 'facturacion.sqlite3').read_bytes(), b'conservar')
            self.assertFalse((root / 'entidad.sqlite3').exists())

    def test_only_one_launcher_can_lock_installation(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = InstallationLock(temp), InstallationLock(temp)
            try:
                self.assertTrue(a.acquire())
                self.assertFalse(b.acquire())
                a.close()
                self.assertTrue(b.acquire())
            finally:
                a.close()
                b.close()

    def test_shutdown_requires_token_and_does_not_stop_from_get(self):
        with tempfile.TemporaryDirectory() as temp:
            stop = threading.Event()
            app = ControlApplication(lambda env, start: [b'app'], temp, 'facturacion', 'run-1', 'secreto', stop)
            def call(method, token=''):
                result = []
                body = app({'PATH_INFO':'/_desktop/shutdown', 'REQUEST_METHOD':method,
                            'HTTP_X_DESKTOP_TOKEN':token, 'wsgi.input':BytesIO()},
                           lambda status, headers: result.append(status))
                return result[0], json.loads(b''.join(body))
            self.assertEqual(call('GET', 'secreto')[0], '403 Forbidden')
            self.assertEqual(call('POST', 'incorrecto')[0], '403 Forbidden')
            self.assertFalse((Path(temp) / 'desktop.stop').exists())
            self.assertEqual(call('POST', 'secreto')[0], '200 OK')
            self.assertEqual((Path(temp) / 'desktop.stop').read_text(), 'run-1')
