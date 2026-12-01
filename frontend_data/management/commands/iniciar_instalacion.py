from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from frontend_data.backup import restored_environment, validate_databases, prevent_known_rollback


class Command(BaseCommand):
    help = 'Inicia ambos servidores de una instalación restaurada y cierra sus procesos al salir.'

    def add_arguments(self, parser):
        parser.add_argument('--directorio', required=True)
        parser.add_argument('--puerto', type=int, default=8000)
        parser.add_argument('--puerto-entidad', type=int, default=8001)

    def handle(self, *args, **options):
        processes = []
        logs = []
        try:
            root = Path(options['directorio']).resolve()
            app_port, entity_port = options['puerto'], options['puerto_entidad']
            env = restored_environment(root, app_port, entity_port)
            env.pop('RUN_MAIN', None)
            validate_databases(root)
            prevent_known_rollback(root)
            # No adoptar servidores de otra ejecución, ni terminar procesos ajenos.
            with ExitStack() as stack:
                for port in (app_port, entity_port):
                    sock = stack.enter_context(socket.socket())
                    sock.bind(('127.0.0.1', port))
            for name, port in (('entidad', entity_port), ('facturacion', app_port)):
                log = (root / f'{name}.log').open('ab')
                logs.append(log)
                cmd = [sys.executable, str(Path(settings.BASE_DIR) / 'manage.py'), 'runserver',
                       f'127.0.0.1:{port}', '--noreload']
                if name == 'entidad':
                    cmd.append('--settings=facturacion_ecf.entity_settings')
                process = subprocess.Popen(cmd, cwd=settings.BASE_DIR, env=env, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                processes.append(process)
                if name == 'entidad':
                    deadline = time.monotonic()+20
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            raise ValueError('La entidad terminó durante el arranque; revisa entidad.log.')
                        try:
                            with build_opener(ProxyHandler({})).open(env['LOCAL_ENTITY_URL']+'/health/', timeout=1) as response:
                                data = json.load(response)
                            from hashlib import sha256
                            expected = sha256(str((root/'entidad.sqlite3').resolve()).encode()).hexdigest()
                            if data.get('instancia') == expected:
                                break
                        except (OSError, URLError):
                            pass
                        time.sleep(.1)
                    else:
                        raise ValueError('La entidad no quedó disponible dentro del plazo.')
            self.stdout.write(f"Instalación restaurada: http://127.0.0.1:{app_port}/ | entidad: http://127.0.0.1:{entity_port}/")
            self.stdout.write('Pulsa Ctrl+C para cerrar ambos servidores.')
            while all(p.poll() is None for p in processes):
                time.sleep(.3)
            raise ValueError('Terminó un servidor. Se cierran los procesos de esta ejecución; revisa los logs.')
        except KeyboardInterrupt:
            self.stdout.write('Cerrando la instalación restaurada.')
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
            raise CommandError(str(error)) from error
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
            for log in logs:
                log.close()
