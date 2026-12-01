import base64
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone as utc
from hashlib import sha256
from io import StringIO
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from django.conf import settings
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.utils import timezone
from lxml import etree

from frontend_data.configuration import get_emisor_info
from frontend_data.sqlite_repository import SQLiteRepository
from .items import resumen_lineas
from .signature import DS, cargar_xml, firmar_xml, verificar_xml
from .signature_testing import CertificadosPruebaMixin
from .xml_document import construir_documento


class XMLDSigTests(CertificadosPruebaMixin, TestCase):
    databases = {'default', 'entidad'}

    def setUp(self):
        super().setUp()
        self.xml, self.info = firmar_xml(self.documento())

    def documento(self, tipo='31'):
        from decimal import Decimal
        from uuid import uuid4
        from frontend_data.entities import LineaFactura
        repo = SQLiteRepository()
        cliente = repo.get_cliente(1 if tipo == '31' else 2)
        linea = LineaFactura(uuid4(), 'servicio', 'Gestión & <soporte>', '', 'Servicio',
                            Decimal('1'), Decimal('100'), Decimal('0'))
        factura = replace(repo.get_factura(1), tipo_ecf=tipo, e_ncf=f'E{tipo}0000000900',
            cliente_id=cliente.id, lineas=(linea,), fecha_emision=timezone.now(),
            monto_total=linea.total, vencimiento_secuencia='31/12/2028')
        return construir_documento(factura, cliente, get_emisor_info(), factura.lineas,
                                   resumen_lineas(factura.lineas), factura.e_ncf)

    def test_both_types_pass_full_xsd_signature_and_entity_processing(self):
        from dgii_mock.service import procesar_recepciones, recibir
        from dgii_mock.models import RecepcionLocal
        from dgii_mock.validation import analizar, comprobar_xsd, validar
        for tipo in ('31', '32'):
            xml, info = firmar_xml(self.documento(tipo))
            self.assertEqual(verificar_xml(xml), info)
            root = analizar(xml.encode())
            self.assertTrue(comprobar_xsd(root, tipo)[0])
            self.assertFalse([c for c in validar(root) if c['estado'] == 'error'])
            self.assertEqual(recibir(xml.encode())[1], 202)
        self.assertEqual(procesar_recepciones(), 2)
        self.assertEqual(set(RecepcionLocal.objects.values_list('estado', flat=True)), {'validado_con_firma'})

    def test_independent_crypto_verifies_signedinfo_and_document_digest(self):
        root = cargar_xml(self.xml)
        signature = root.find(f'{{{DS}}}Signature')
        signed_info = signature.find(f'{{{DS}}}SignedInfo')
        cert = x509.load_pem_x509_certificate(self.certificado_prueba.read_bytes())
        cert.public_key().verify(base64.b64decode(signature.findtext(f'{{{DS}}}SignatureValue')),
            etree.tostring(signed_info, method='c14n', exclusive=False, with_comments=False),
            padding.PKCS1v15(), hashes.SHA256())
        expected = signed_info.findtext(f'{{{DS}}}Reference/{{{DS}}}DigestValue')
        root.remove(signature)
        digest = sha256(etree.tostring(root, method='c14n', exclusive=False, with_comments=False)).digest()
        self.assertEqual(base64.b64encode(digest).decode(), expected)

    def test_modified_document_signature_and_whitespace_are_rejected(self):
        changes = [self.xml.replace('100.00', '101.00'),
                   self.xml.replace('<ECF>', '<ECF>\n  ', 1)]
        root = cargar_xml(self.xml)
        root.find(f'{{{DS}}}Signature/{{{DS}}}SignatureValue').text = base64.b64encode(b'wrong').decode()
        changes.append(etree.tostring(root))
        for xml in changes:
            with self.subTest(xml=str(xml)[:60]), self.assertRaises(ValueError):
                verificar_xml(xml)

    def test_missing_or_duplicate_signature_and_duplicate_header_are_rejected(self):
        with self.assertRaises(ValueError):
            verificar_xml(self.documento())
        root = cargar_xml(self.xml)
        root.insert(0, deepcopy(root[-1]))
        with self.assertRaises(ValueError):
            verificar_xml(etree.tostring(root))
        root = cargar_xml(self.xml)
        root.insert(0, deepcopy(root.find('Encabezado')))
        with self.assertRaises(ValueError):
            verificar_xml(etree.tostring(root))

    def test_external_and_fragment_references_and_xpath_transforms_are_rejected(self):
        for uri in ('https://example.invalid/payload', 'file:///secret', '#partial'):
            root = cargar_xml(self.xml)
            root.find(f'{{{DS}}}Signature/{{{DS}}}SignedInfo/{{{DS}}}Reference').set('URI', uri)
            with self.subTest(uri=uri), self.assertRaisesRegex(ValueError, 'referencia URI vacía'):
                verificar_xml(etree.tostring(root))
        root = cargar_xml(self.xml)
        root.find(f'.//{{{DS}}}Transform').set('Algorithm', 'http://www.w3.org/TR/1999/REC-xpath-19991116')
        with self.assertRaisesRegex(ValueError, 'Transformaciones'):
            verificar_xml(etree.tostring(root))

    def test_sha1_and_other_canonicalization_are_rejected(self):
        root = cargar_xml(self.xml)
        root.find(f'.//{{{DS}}}SignatureMethod').set('Algorithm', DS + 'rsa-sha1')
        with self.assertRaises(ValueError):
            verificar_xml(etree.tostring(root))
        root = cargar_xml(self.xml)
        root.find(f'.//{{{DS}}}CanonicalizationMethod').set('Algorithm', 'http://www.w3.org/2001/10/xml-exc-c14n#')
        with self.assertRaisesRegex(ValueError, 'Canonicalización'):
            verificar_xml(etree.tostring(root))

    def test_public_certificate_in_document_is_not_automatically_trusted(self):
        self.confianza_prueba.unlink()
        with self.assertRaisesRegex(ValueError, 'no registrado'):
            verificar_xml(self.xml)

    def sustituir_certificado(self, rnc=None, expired=False, future=False, digital=True):
        key = serialization.load_pem_private_key((Path(settings.LOCAL_XML_SIGNING_DIR) / 'clave.pem').read_bytes(),
            password=(Path(settings.LOCAL_XML_SIGNING_DIR) / 'clave.password').read_bytes())
        rnc = rnc or get_emisor_info()['rnc_raw']
        name = x509.Name([x509.NameAttribute(NameOID.SERIAL_NUMBER, rnc)])
        now = datetime.now(utc.utc)
        start = now + timedelta(days=1) if future else now - timedelta(days=2)
        end = now - timedelta(days=1) if expired else now + timedelta(days=2)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(start).not_valid_after(end)
                .add_extension(x509.KeyUsage(digital_signature=digital, content_commitment=False,
                    key_encipherment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False,
                    crl_sign=False, encipher_only=False, decipher_only=False), critical=True).sign(key, hashes.SHA256()))
        self.certificado_prueba.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        root = cargar_xml(self.xml)
        root.find(f'.//{{{DS}}}X509Certificate').text = base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()
        return etree.tostring(root)

    def test_expired_future_wrong_owner_and_disallowed_key_usage_are_rejected(self):
        for options, message in (({'expired': True}, 'vigente'), ({'future': True}, 'vigente'),
                                 ({'rnc': '999888777'}, 'RNC'), ({'digital': False}, 'permite firma')):
            with self.subTest(options=options):
                xml = self.sustituir_certificado(**options)
                with self.assertRaisesRegex(ValueError, message):
                    verificar_xml(xml)
                with self.assertRaisesRegex(ValueError, message):
                    firmar_xml(self.documento())

    def test_signing_fails_with_missing_material_wrong_key_or_preexisting_signature(self):
        with self.assertRaisesRegex(ValueError, 'ya contiene'):
            firmar_xml(self.xml)
        directory = Path(settings.LOCAL_XML_SIGNING_DIR)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        (directory / 'clave.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption((directory / 'clave.password').read_bytes())))
        with self.assertRaisesRegex(ValueError, 'no corresponde'):
            firmar_xml(self.documento())
        (directory / 'clave.pem').unlink()
        with self.assertRaisesRegex(ValueError, 'Material de firma no disponible'):
            firmar_xml(self.documento())

    def test_certificate_command_requires_explicit_trust_and_refuses_overwrite(self):
        signing = self.material_prueba / 'otra-firma'
        trust = self.material_prueba / 'otra-confianza'
        rnc = get_emisor_info()['rnc_raw']
        with override_settings(LOCAL_XML_SIGNING_DIR=signing, LOCAL_XML_TRUST_DIR=trust):
            call_command('crear_certificado_desarrollo', rnc=rnc, stdout=StringIO())
            self.assertFalse(trust.exists())
            original = (signing / 'clave.pem').read_bytes()
            with self.assertRaises(CommandError):
                call_command('crear_certificado_desarrollo', rnc=rnc, stdout=StringIO())
            self.assertEqual((signing / 'clave.pem').read_bytes(), original)
            call_command('confiar_certificado', rnc=rnc, archivo=str(signing / 'certificado.pem'), stdout=StringIO())
            xml, _ = firmar_xml(self.documento())
            self.assertTrue(verificar_xml(xml))
