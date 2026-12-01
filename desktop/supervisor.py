"""Supervisión, instancia única y cierre de los procesos creados por el lanzador."""
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from .bootstrap import initialize_databases

# Inno Setup comprueba este objeto antes de actualizar o desinstalar.
APP_MUTEX = 'Local\\FacturacionElectronica.Desktop'


def executable_command():
    if getattr(sys, 'frozen', False):
        return [sys.executable]
    return [sys.executable, str(Path(__file__).resolve().parents[1] / 'launcher.py')]


def request(url, *, token=None):
    headers = {'X-Desktop-Token': token} if token else {}
    req = Request(url, headers=headers, method='POST' if token else 'GET', data=b'' if token else None)
    with build_opener(ProxyHandler({})).open(req, timeout=2) as response:
        return json.load(response)


class InstallationLock:
    def __init__(self, root):
        self.path, self.stream = Path(root) / 'desktop.lock', None
        self.installer_mutex = None

    def acquire(self):
        stream = self.path.open('a+b')
        try:
            if os.fstat(stream.fileno()).st_size == 0:
                stream.write(b'0')
                stream.flush()
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            stream.close()
            return False
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel.CreateMutexW.restype = wintypes.HANDLE
            handle = kernel.CreateMutexW(None, False, APP_MUTEX)
            if not handle:
                stream.close()
                raise ctypes.WinError(ctypes.get_last_error())
            self.installer_mutex = handle
        self.stream = stream
        return True

    def close(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        if self.installer_mutex:
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel.CloseHandle(self.installer_mutex)
            self.installer_mutex = None


def running_installation(root, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            data = json.loads((Path(root) / 'desktop.json').read_text(encoding='utf-8'))
            if all(request(data[role] + '/_desktop/health') == {'servicio': role, 'ejecucion': data['ejecucion']}
                   for role in ('facturacion', 'entidad')):
                return data
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(.25)
    raise RuntimeError('La instalación ya está abierta pero todavía no responde. Revisa la ventana y los registros.')


class Supervisor:
    def __init__(self, root, app_port, entity_port):
        self.root, self.app_port, self.entity_port = Path(root), app_port, entity_port
        self.run_id, self.token = str(uuid4()), secrets.token_urlsafe(48)
        self.processes = []
        self.stopping = threading.Event()
        self.mutex = threading.Lock()
        self.urls = {'facturacion': f'http://127.0.0.1:{app_port}', 'entidad': f'http://127.0.0.1:{entity_port}'}

    def start(self, progress=lambda message: None):
        from contextlib import ExitStack
        # No adoptar ni terminar servicios que estén usando estos puertos.
        with ExitStack() as stack:
            for port in (self.app_port, self.entity_port):
                sock = stack.enter_context(socket.socket())
                if os.name == 'nt':
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                try:
                    sock.bind(('127.0.0.1', port))
                except OSError as error:
                    raise RuntimeError(f'El puerto {port} está ocupado. Cierra la otra instalación o usa otros puertos.') from error
        progress('Preparando la instalación...')
        initialize_databases(self.root)
        # Las restauraciones mantienen los controles de compatibilidad y contadores.
        if (self.root / 'instalacion.json').exists():
            import django
            django.setup()
            from frontend_data.backup import restored_environment, prevent_known_rollback
            restored_environment(self.root, self.app_port, self.entity_port)
            prevent_known_rollback(self.root)
        metadata = {**self.urls, 'ejecucion': self.run_id, 'token': self.token, 'pid': os.getpid()}
        path = self.root / 'desktop.json'
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(metadata), encoding='utf-8')
        os.replace(temporary, path)
        for role in ('entidad', 'facturacion'):
            if self.stopping.is_set():
                raise InterruptedError('Arranque cancelado.')
            progress('Iniciando entidad local...' if role == 'entidad' else 'Iniciando facturación...')
            cmd = executable_command() + ['--data-dir', str(self.root), '--port', str(self.app_port),
                   '--entity-port', str(self.entity_port), '--service', role, '--parent-pid', str(os.getpid()),
                   '--run-id', self.run_id]
            env = dict(os.environ, FACTURACION_DESKTOP_RUN_TOKEN=self.token)
            with self.mutex:
                if self.stopping.is_set():
                    raise InterruptedError('Arranque cancelado.')
                process = subprocess.Popen(cmd, env=env, cwd=self.root, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                self.processes.append((role, process))
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline and not self.stopping.is_set():
                if process.poll() is not None:
                    raise RuntimeError(f'No se pudo iniciar {role}. Revisa logs/{role}.log.')
                try:
                    if request(self.urls[role] + '/_desktop/health') == {'servicio': role, 'ejecucion': self.run_id}:
                        break
                except (OSError, ValueError):
                    pass
                self.stopping.wait(.2)
            else:
                raise RuntimeError(f'{role} no quedó disponible. Revisa la carpeta logs.')
        progress('Facturación y entidad local disponibles.')
        return metadata

    def poll(self):
        signal = self.root / 'desktop.stop'
        try:
            if signal.read_text(encoding='ascii') == self.run_id:
                return False
        except FileNotFoundError:
            pass
        if self.stopping.is_set():
            return False
        for role, process in self.processes:
            if process.poll() is not None:
                raise RuntimeError(f'Terminó {role}. Revisa logs/{role}.log; se cerrarán ambos servicios.')
        return True

    def close(self):
        self.stopping.set()
        with self.mutex:
            processes = list(reversed(self.processes))
        for role, process in processes:
            if process.poll() is None:
                try:
                    request(self.urls[role] + '/_desktop/stop-service', token=self.token)
                except (OSError, ValueError):
                    pass
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    logging.warning('Cierre forzado del proceso propio %s.', role)
                    process.terminate()
                    process.wait(timeout=5)
        logging.info('Se cerraron los procesos de esta ejecución.')
