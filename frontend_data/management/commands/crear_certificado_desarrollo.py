from django.core.management.base import BaseCommand, CommandError

from comprobantes.certificates import confiar_certificado, crear_certificado
from frontend_data.configuration import get_emisor_info


class Command(BaseCommand):
    help = 'Crea certificado X.509 y clave cifrada de desarrollo; sin validez fiscal.'

    def add_arguments(self, parser):
        parser.add_argument('--rnc', help='Por defecto, RNC de la configuración del emisor.')
        parser.add_argument('--confiar-en-entidad', action='store_true',
                            help='Registra expresamente el certificado público en la entidad local.')

    def handle(self, *args, **options):
        rnc = options['rnc'] or get_emisor_info()['rnc_raw']
        try:
            path = crear_certificado(rnc)
            if options['confiar_en_entidad']:
                confiar_certificado(path.read_bytes(), rnc)
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f'Certificado de desarrollo creado para {rnc}: {path}'))
