import json
from pathlib import Path
from django.core.management.base import CommandError
from frontend_data.backup_cli import BackupCommand
from frontend_data.new_business import prepare_new_business


class Command(BackupCommand):
    help = 'Con servidores detenidos, respalda y vacía los datos comerciales de ambas bases.'

    def add_arguments(self, parser):
        parser.add_argument('--respaldo', required=True)
        parser.add_argument('--confirmar', required=True, choices=['NUEVO_NEGOCIO'])
        self.add_key(parser)

    def handle(self, *args, **options):
        import sqlite3
        if options['confirmar'] != 'NUEVO_NEGOCIO':
            raise CommandError('Se requiere la confirmación explícita NUEVO_NEGOCIO.')
        try:
            result = prepare_new_business(Path(options['respaldo']), self.password(options, confirm=True))
        except (ValueError, OSError, sqlite3.Error) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(result, ensure_ascii=False))
