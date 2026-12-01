from frontend_data.backup import verify_backup
from frontend_data.backup_cli import BackupCommand


class Command(BackupCommand):
    help = 'Comprueba cifrado, archivos, SQLite, XML, TrackId y contadores sin restaurar.'

    def add_arguments(self, parser):
        parser.add_argument('--archivo', required=True)
        self.add_key(parser)

    def handle(self, *args, **options):
        self.perform(lambda: verify_backup(options['archivo'], self.password(options)))
