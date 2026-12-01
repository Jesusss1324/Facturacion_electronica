import getpass
import json
from pathlib import Path
import sqlite3
from zipfile import BadZipFile

from django.core.management.base import BaseCommand, CommandError


class BackupCommand(BaseCommand):
    def add_key(self, parser):
        parser.add_argument('--clave-archivo', help='Archivo privado con la clave; si se omite se solicita sin mostrarla.')

    def password(self, options, confirm=False):
        if options.get('clave_archivo'):
            path = Path(options['clave_archivo'])
            if path.stat().st_size > 4096:
                raise ValueError('Archivo de clave demasiado grande.')
            return path.read_bytes().strip()
        password = getpass.getpass('Clave de recuperación: ')
        if confirm and password != getpass.getpass('Repite la clave: '):
            raise ValueError('Las claves no coinciden.')
        return password

    def perform(self, action):
        try:
            manifest = action()
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error, BadZipFile) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps({'creado_utc': manifest['creado_utc'], **manifest['resumen']}, ensure_ascii=False))
