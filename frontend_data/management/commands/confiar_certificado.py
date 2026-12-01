from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from comprobantes.certificates import confiar_certificado


class Command(BaseCommand):
    help = 'Registra un certificado público por RNC en la confianza de la entidad local.'

    def add_arguments(self, parser):
        parser.add_argument('--archivo', required=True)
        parser.add_argument('--rnc', required=True)

    def handle(self, *args, **options):
        try:
            path = confiar_certificado(Path(options['archivo']).read_bytes(), options['rnc'])
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f'Confianza local registrada: {path.name}')
