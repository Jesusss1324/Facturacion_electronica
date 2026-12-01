from pathlib import Path
import secrets
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Genera una clave aleatoria de recuperación, sin mostrarla ni sobrescribir archivos.'

    def add_arguments(self, parser):
        parser.add_argument('--archivo', required=True)

    def handle(self, *args, **options):
        path = Path(options['archivo']).resolve()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as output:
                path.chmod(0o600)
                output.write(secrets.token_urlsafe(48).encode())
        except OSError as error:
            raise CommandError('No se pudo crear la clave; no se sobrescriben archivos existentes.') from error
        self.stdout.write(f'Clave creada en {path}. Guarda una copia separada del respaldo.')
