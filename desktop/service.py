"""Cada servicio usa un proceso del mismo ejecutable y un trabajador cancelable."""
import ctypes
import hmac
import json
import logging
import os
from pathlib import Path
import threading


def watch_parent(parent_pid, stop):
    """Cerrar también si Windows termina abruptamente el lanzador."""
    if os.name == 'nt':
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x00100000, False, parent_pid)
        if not handle:
            stop.set()
            return
        try:
            while not stop.is_set():
                if kernel.WaitForSingleObject(handle, 500) != 258:  # WAIT_TIMEOUT
                    stop.set()
        finally:
            kernel.CloseHandle(handle)
    else:
        while not stop.wait(.5):
            try:
                os.kill(parent_pid, 0)
            except ProcessLookupError:
                stop.set()


class ControlApplication:
    def __init__(self, application, root, role, run_id, token, stop):
        self.application, self.root, self.role = application, Path(root), role
        self.run_id, self.token, self.stop = run_id, token, stop

    def __call__(self, environ, start_response):
        path = environ.get('PATH_INFO', '')
        if not path.startswith('/_desktop/'):
            return self.application(environ, start_response)
        status = '200 OK'
        if path == '/_desktop/health' and environ['REQUEST_METHOD'] == 'GET':
            body = {'servicio': self.role, 'ejecucion': self.run_id}
        elif (path in ('/_desktop/stop-service', '/_desktop/shutdown')
              and environ['REQUEST_METHOD'] == 'POST'
              and hmac.compare_digest(environ.get('HTTP_X_DESKTOP_TOKEN', ''), self.token)):
            body = {'cerrando': True}
            if path.endswith('/shutdown'):
                (self.root / 'desktop.stop').write_text(self.run_id, encoding='ascii')
            else:
                self.stop.set()
        else:
            status, body = '403 Forbidden', {'error': 'Acción no autorizada.'}
        raw = json.dumps(body).encode('utf-8')
        start_response(status, [('Content-Type', 'application/json'), ('Content-Length', str(len(raw))),
                                ('Cache-Control', 'no-store')])
        return [raw]


def run_service(root, role, app_port, entity_port, parent_pid, run_id):
    from .bootstrap import configure_environment, setup_logging
    configure_environment(root, app_port, entity_port, entity=role == 'entidad')
    setup_logging(root, role)
    token = os.environ['FACTURACION_DESKTOP_RUN_TOKEN']
    stop = threading.Event()
    threading.Thread(target=watch_parent, args=(parent_pid, stop), daemon=True).start()
    import django
    django.setup()
    from django.conf import settings
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connections
    from waitress import create_server
    from whitenoise import WhiteNoise
    alias = 'entidad' if role == 'entidad' else 'default'
    call_command('migrate', database=alias, interactive=False, verbosity=0)
    # Resolver las vistas antes de anunciar disponibilidad también detecta imports
    # dinámicos omitidos durante el empaquetado.
    call_command('check', verbosity=0)
    if role == 'entidad':
        from dgii_mock.security import token as entity_token
        from dgii_mock.runtime import ejecutar as work
        entity_token(create=True)
    else:
        from frontend_data.installation import prepare_existing_company
        prepare_existing_company()
        from frontend_data.worker import ejecutar as work
    connections.close_all()
    application = WhiteNoise(get_wsgi_application(), root=str(settings.STATIC_ROOT), prefix='/static/')
    application = ControlApplication(application, root, role, run_id, token, stop)
    server = create_server(application, host='127.0.0.1', port=entity_port if role == 'entidad' else app_port,
                           threads=4, asyncore_loop_timeout=.2, max_request_body_size=4*1024*1024)
    worker = threading.Thread(target=work, kwargs={'stop_event': stop}, name=f'trabajador-{role}', daemon=True)
    def serve():
        try:
            server.run()
        except OSError:
            # El bucle puede estar esperando select() cuando cerramos sus sockets.
            if not stop.is_set():
                logging.exception('Falló el servidor HTTP de %s.', role)
                stop.set()
    http = threading.Thread(target=serve, name=f'http-{role}', daemon=True)
    try:
        worker.start()
        http.start()
        logging.info('Servicio %s listo en 127.0.0.1:%s', role, entity_port if role == 'entidad' else app_port)
        while not stop.wait(.2):
            if not http.is_alive() or not worker.is_alive():
                raise RuntimeError(f'Terminó un componente del servicio {role}.')
    finally:
        stop.set()
        server.task_dispatcher.shutdown(timeout=5)
        worker.join(timeout=12)
        server.close()
        for channel in list(server._map.values()):
            channel.close()
        http.join(timeout=2)
        connections.close_all()
        logging.info('Servicio %s cerrado.', role)
