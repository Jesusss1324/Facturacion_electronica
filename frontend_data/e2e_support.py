"""Infraestructura E2E local: procesos y HTTP reales, sin sustituir servicios."""
from dataclasses import dataclass
from contextlib import closing
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import (HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler,
                            Request, build_opener)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass
class Respuesta:
    status: int
    headers: object
    body: bytes

    def json(self):
        return json.loads(self.body)


class Http:
    def __init__(self, base):
        self.base = base
        self.cookies = CookieJar()
        self.opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(self.cookies))

    def request(self, path, data=None, *, headers=None, method=None):
        request = Request(self.base + path, data=data, headers=headers or {}, method=method)
        try:
            response = self.opener.open(request, timeout=8)
        except HTTPError as error:
            response = error
        with response:
            return Respuesta(response.status, response.headers, response.read())

    def get(self, path):
        return self.request(path)

    def post(self, path, fields, *, csrf=True):
        fields = dict(fields)
        if csrf:
            tokens = [c.value for c in self.cookies if c.name.endswith('csrftoken')]
            if not tokens:
                raise AssertionError('Falta cookie CSRF real antes del POST.')
            fields['csrfmiddlewaretoken'] = tokens[-1]
        return self.request(path, urlencode(fields).encode(),
                            headers={'Content-Type': 'application/x-www-form-urlencoded'})


class Inputs(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.values = {}
        self.feed(body.decode('utf-8'))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('name'):
            self.values[attrs['name']] = attrs.get('value', '')


class Relay:
    """Proxy de fallos exclusivamente de prueba, delante de la entidad real.

    No modifica el XML ni fabrica respuestas fiscales. Puede cortar una conexión
    antes de entregarla o retener una respuesta real para interrumpir al emisor.
    """
    def __init__(self, port):
        self.target = f'http://127.0.0.1:{port}'
        self.records = []
        self.lock = threading.Lock()
        self.fault = None
        self.received = threading.Event()
        self.release = threading.Event()
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.forward()

            def do_POST(self):
                self.forward()

            def forward(self):
                raw = self.rfile.read(int(self.headers.get('Content-Length', '0'))) if self.command == 'POST' else None
                with relay.lock:
                    fault = relay.fault if self.command == 'POST' and self.path == '/api/recepciones/' else None
                    if fault:
                        relay.fault = None
                    record = {'method': self.command, 'path': self.path, 'body': raw, 'status': None, 'fault': fault}
                    relay.records.append(record)
                if fault == 'drop_before':
                    self.close_connection = True
                    self.connection.close()
                    return
                try:
                    result = Http(relay.target).request(self.path, raw, method=self.command,
                        headers={k: v for k, v in self.headers.items()
                                 if k.lower() in ('authorization', 'content-type', 'accept')})
                    with relay.lock:
                        record['status'] = result.status
                    if fault == 'hold_after':
                        relay.received.set()
                        relay.release.wait(30)
                    self.send_response(result.status)
                    self.send_header('Content-Type', result.headers.get('Content-Type', 'application/json'))
                    self.send_header('Content-Length', str(len(result.body)))
                    self.end_headers()
                    self.wfile.write(result.body)
                except (OSError, URLError):
                    self.close_connection = True

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def arm(self, fault):
        with self.lock:
            self.fault = fault
            self.received.clear()
            self.release.clear()

    def trace(self, encf):
        with self.lock:
            return [dict(r) for r in self.records if
                    (r['body'] and encf.encode() in r['body']) or
                    (r['path'].startswith('/api/consulta/') and encf in r['path'])]

    def clear_trace(self):
        with self.lock:
            self.records.clear()

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class Instalacion:
    def __init__(self, base):
        self.base = Path(base)
        temporary = self.base / 'tmp'
        temporary.mkdir(exist_ok=True)
        self.directory = tempfile.TemporaryDirectory(prefix='e2e-', dir=temporary)
        self.root = Path(self.directory.name)
        self.processes = {}
        self.logs = []
        self.relay = None

    def initialize(self):
        # Reservar ambos puertos simultáneamente evita obtener dos veces el mismo.
        with socket.socket() as app, socket.socket() as entity:
            app.bind(('127.0.0.1', 0)); entity.bind(('127.0.0.1', 0))
            self.app_port, self.entity_port = app.getsockname()[1], entity.getsockname()[1]
        self.relay = Relay(self.entity_port)
        self.env = dict(os.environ, DJANGO_SETTINGS_MODULE='facturacion_ecf.settings',
            FACTURACION_DB=str(self.root / 'facturacion.sqlite3'), ENTIDAD_DB=str(self.root / 'entidad.sqlite3'),
            LOCAL_ENTITY_URL=self.relay.url, LOCAL_ENTITY_TOKEN_FILE=str(self.root / 'api.key'),
            LOCAL_XML_SIGNING_DIR=str(self.root / 'firma'), LOCAL_XML_TRUST_DIR=str(self.root / 'confianza'),
            LOCAL_VERIFICATION_BASE_URL=f'http://127.0.0.1:{self.app_port}',
            NO_PROXY='127.0.0.1,localhost', PYTHONUTF8='1', PYTHONUNBUFFERED='1', FACTURACION_DIAGNOSTICO_MOCK='1')
        self.env.pop('RUN_MAIN', None)
        setup = '''
import django
django.setup()
from datetime import date
from django.core.management import call_command
from frontend_data.models import SecuenciaLocal
from dgii_mock.models import RangoLocal
from dgii_mock.security import token
call_command('migrate', interactive=False, verbosity=0)
call_command('migrate', database='entidad', interactive=False, verbosity=0)
from usuarios.models import Usuario
Usuario.objects.create_user(username='operador-e2e', password='Acceso-real-e2e!2038', rol='admin')
vencimiento = date(date.today().year + 1, 12, 31)
SecuenciaLocal.objects.update(vencimiento=vencimiento)
RangoLocal.objects.update(vencimiento=vencimiento)
call_command('crear_certificado_desarrollo', confiar_en_entidad=True, verbosity=0)
token(create=True)
'''
        result = subprocess.run([sys.executable, '-c', setup], cwd=self.base, env=self.env,
                                capture_output=True, text=True, encoding='utf-8', timeout=60,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if result.returncode:
            raise AssertionError('No se pudo inicializar la instalación E2E: ' + result.stderr[-3000:])
        self.app_url = f'http://127.0.0.1:{self.app_port}'
        self.entity_url = f'http://127.0.0.1:{self.entity_port}'
        self.start('entidad')
        self.start('facturacion')

    def start(self, name):
        if name in self.processes:
            raise AssertionError(f'Proceso {name} ya iniciado.')
        entity = name == 'entidad'
        port = self.entity_port if entity else self.app_port
        command = [sys.executable, str(self.base / 'manage.py'), 'runserver',
                   f'127.0.0.1:{port}', '--noreload', '--nostatic']
        if entity:
            command.append('--settings=facturacion_ecf.entity_settings')
        log = (self.root / f'{name}.log').open('ab')
        self.logs.append(log)
        process = subprocess.Popen(command, cwd=self.base, env=self.env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        self.processes[name] = process
        http = Http(self.entity_url if entity else self.app_url)
        def ready():
            if process.poll() is not None:
                raise AssertionError(f'{name} terminó durante el arranque.\n' + self.diagnostics())
            try:
                response = http.get('/health/' if entity else '/acceso/iniciar-sesion/')
                return response.status == 200
            except (OSError, URLError):
                return False
        self.wait(ready, timeout=25, message=f'Arranque de {name}')

    def stop(self, name, hard=False):
        process = self.processes.pop(name, None)
        if process is not None and process.poll() is None:
            process.kill() if hard else process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def rows(self, database, sql, params=()):
        path = self.root / f'{database}.sqlite3'
        with closing(sqlite3.connect('file:' + path.as_posix() + '?mode=ro', uri=True, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(r) for r in connection.execute(sql, params)]

    def wait(self, condition, *, timeout=20, message='Condición E2E'):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            result = condition()
            if result:
                return result
            time.sleep(.1)
        raise AssertionError(message + ' no se cumplió dentro del plazo.\n' + self.diagnostics())

    def diagnostics(self):
        return '\n'.join(name + ':\n' + (self.root / f'{name}.log').read_text(encoding='utf-8', errors='replace')[-2000:]
                         for name in ('facturacion', 'entidad') if (self.root / f'{name}.log').exists())

    def close(self):
        if self.relay:
            self.relay.release.set()
        try:
            for name in list(self.processes):
                self.stop(name)
            if self.relay:
                self.relay.close()
        finally:
            for log in self.logs:
                log.close()
            self.root.resolve().relative_to((self.base / 'tmp').resolve())
            if not self.root.name.startswith('e2e-'):
                raise AssertionError('Directorio de limpieza ajeno a esta instalación E2E.')
            self.directory.cleanup()
