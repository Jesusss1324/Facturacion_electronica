from frontend_data.backup import restore_backup
from frontend_data.backup_cli import BackupCommand


class Command(BackupCommand):
    help = 'Restaura una copia verificada en una carpeta nueva; nunca sustituye una instalación.'

    def add_arguments(self, parser):
        parser.add_argument('--archivo', required=True)
        parser.add_argument('--destino', required=True)
        self.add_key(parser)

    def handle(self, *args, **options):
        self.perform(lambda: restore_backup(options['archivo'], options['destino'], self.password(options)))
