from frontend_data.backup import create_backup
from frontend_data.backup_cli import BackupCommand


class Command(BackupCommand):
    help = 'Respalda ambas bases y material de instalación en un archivo cifrado.'

    def add_arguments(self, parser):
        parser.add_argument('--salida', required=True)
        self.add_key(parser)

    def handle(self, *args, **options):
        self.perform(lambda: create_backup(options['salida'], self.password(options, confirm=True)))
