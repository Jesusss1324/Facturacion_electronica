"""Material criptográfico efímero para pruebas; nunca usa la clave de la instalación."""
from pathlib import Path
import tempfile

from django.test import override_settings

from frontend_data.configuration import get_emisor_info
from .certificates import confiar_certificado, crear_certificado


class CertificadosPruebaMixin:
    def setUp(self):
        super().setUp()
        root = Path(__file__).resolve().parent.parent / 'tmp'
        root.mkdir(exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(directory.cleanup)
        self.material_prueba = Path(directory.name)
        override = override_settings(LOCAL_XML_SIGNING_DIR=self.material_prueba / 'firma',
                                     LOCAL_XML_TRUST_DIR=self.material_prueba / 'confianza')
        override.enable()
        self.addCleanup(override.disable)
        self.certificado_prueba = crear_certificado(get_emisor_info()['rnc_raw'])
        self.confianza_prueba = confiar_certificado(self.certificado_prueba.read_bytes(), get_emisor_info()['rnc_raw'])
