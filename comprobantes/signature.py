"""Perfil XML-DSig local: documento completo, RSA-SHA256 y C14N 1.0 inclusiva."""
import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.conf import settings
from lxml import etree
from signxml import (CanonicalizationMethod, DigestAlgorithm, SignatureConfiguration,
                     SignatureMethod, XMLSigner, XMLVerifier, methods)
from signxml.exceptions import SignXMLException

DS = 'http://www.w3.org/2000/09/xmldsig#'
C14N = CanonicalizationMethod.CANONICAL_XML_1_0
NS = {'ds': DS}
ENVELOPED = DS + 'enveloped-signature'


def cargar_xml(raw, preparar=False):
    if isinstance(raw, str):
        raw = raw.encode('utf-8')
    if not raw or len(raw) > 1024 * 1024:
        raise ValueError('XML vacío o mayor de 1 MiB.')
    try:
        root = etree.fromstring(raw, etree.XMLParser(
            resolve_entities=False, load_dtd=False, no_network=True, remove_blank_text=preparar))
    except etree.XMLSyntaxError as error:
        raise ValueError('XML mal formado.') from error
    if root.tag != 'ECF' or root.getroottree().docinfo.doctype or any(isinstance(n, etree._Entity) for n in root.iter()):
        raise ValueError('Se requiere ECF sin namespace, DTD ni entidades.')
    return root


def comprobar_certificado(cert, rnc):
    try:
        _comprobar_certificado(cert, rnc)
    except (UnsupportedAlgorithm, x509.DuplicateExtension) as error:
        raise ValueError('Certificado con algoritmo o extensiones no admitidos.') from error


def _comprobar_certificado(cert, rnc):
    now = datetime.now(timezone.utc)
    if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
        raise ValueError('Certificado vencido o aún no vigente.')
    serial = cert.subject.get_attributes_for_oid(NameOID.SERIAL_NUMBER)
    if len(serial) != 1 or serial[0].value != rnc:
        raise ValueError('El titular del certificado no corresponde al RNC emisor.')
    public = cert.public_key()
    if not isinstance(public, rsa.RSAPublicKey) or public.key_size < 2048:
        raise ValueError('Se requiere certificado RSA de al menos 2048 bits.')
    try:
        if not cert.extensions.get_extension_for_class(x509.KeyUsage).value.digital_signature:
            raise ValueError('El certificado no permite firma digital.')
    except x509.ExtensionNotFound as error:
        raise ValueError('El certificado no declara uso de firma digital.') from error


def metadatos(cert, fecha):
    return {'sha256_certificado': cert.fingerprint(hashes.SHA256()).hex(),
            'serial_certificado': str(cert.serial_number), 'fecha_firma': fecha,
            'algoritmo': 'RSA-SHA256', 'canonicalizacion': 'C14N 1.0',
            'entorno': 'desarrollo-local'}


def firmar_xml(xml):
    root = cargar_xml(xml, preparar=True)
    if root.xpath('.//ds:Signature', namespaces=NS) or root.find('FechaHoraFirma') is not None:
        raise ValueError('El documento ya contiene firma o fecha de firma; no se vuelve a firmar.')
    rnc = root.findtext('Encabezado/Emisor/RNCEmisor', '')
    directory = Path(settings.LOCAL_XML_SIGNING_DIR)
    try:
        cert_pem = (directory / 'certificado.pem').read_bytes()
        key_pem = (directory / 'clave.pem').read_bytes()
        password = (directory / 'clave.password').read_bytes()
    except OSError as error:
        raise ValueError('Material de firma no disponible. Ejecuta crear_certificado_desarrollo.') from error
    cert = x509.load_pem_x509_certificate(cert_pem)
    comprobar_certificado(cert, rnc)
    key = serialization.load_pem_private_key(key_pem, password=password)
    if not isinstance(key, rsa.RSAPrivateKey) or key.public_key().public_numbers() != cert.public_key().public_numbers():
        raise ValueError('La clave privada no corresponde al certificado.')
    # El comentario del generador describe el borrador sin firma; no se traslada al firmado.
    for comment in root.xpath('//comment()'):
        comment.getparent().remove(comment)
    fecha = datetime.now(ZoneInfo('America/Santo_Domingo')).strftime('%d-%m-%Y %H:%M:%S')
    etree.SubElement(root, 'FechaHoraFirma').text = fecha
    signed = XMLSigner(method=methods.enveloped, signature_algorithm=SignatureMethod.RSA_SHA256,
                       digest_algorithm=DigestAlgorithm.SHA256, c14n_algorithm=C14N).sign(
                           root, key=key, cert=cert_pem)
    raw = etree.tostring(signed, encoding='utf-8', xml_declaration=True, pretty_print=False)
    # Autoverificación criptográfica sin depender del almacén de confianza del receptor.
    verificar_xml(raw, certificado_confiable=cert)
    return raw.decode('utf-8'), metadatos(cert, fecha)


def verificar_xml(xml, *, certificado_confiable=None):
    root = cargar_xml(xml)
    signatures = root.xpath('.//ds:Signature', namespaces=NS)
    if len(signatures) != 1 or signatures[0].getparent() is not root or root[-1] is not signatures[0]:
        raise ValueError('Se exige una única firma XML-DSig al final de ECF.')
    signature = signatures[0]
    refs = signature.findall(f'{{{DS}}}SignedInfo/{{{DS}}}Reference')
    if len(refs) != 1 or refs[0].get('URI') != '':
        raise ValueError('La firma debe cubrir todo ECF con una sola referencia URI vacía.')
    transforms = refs[0].findall(f'{{{DS}}}Transforms/{{{DS}}}Transform')
    if [t.get('Algorithm') for t in transforms] != [ENVELOPED, C14N.value] or any(len(t) for t in transforms):
        raise ValueError('Transformaciones de firma fuera del perfil local.')
    canonical = signature.find(f'{{{DS}}}SignedInfo/{{{DS}}}CanonicalizationMethod')
    if canonical is None or canonical.get('Algorithm') != C14N.value or len(canonical):
        raise ValueError('Canonicalización fuera del perfil local.')
    certificates = signature.findall(f'{{{DS}}}KeyInfo/{{{DS}}}X509Data/{{{DS}}}X509Certificate')
    if len(certificates) != 1:
        raise ValueError('Se exige un único certificado X.509 en la firma.')
    try:
        cert = x509.load_der_x509_certificate(base64.b64decode(''.join((certificates[0].text or '').split()), validate=True))
    except (ValueError, TypeError) as error:
        raise ValueError('Certificado X.509 de firma inválido.') from error
    rnc = root.findtext('Encabezado/Emisor/RNCEmisor', '')
    comprobar_certificado(cert, rnc)
    fingerprint = cert.fingerprint(hashes.SHA256()).hex()
    if certificado_confiable is None:
        # Pin explícito de certificado público; jamás se confía sólo en KeyInfo.
        if not rnc.isascii() or not rnc.isdigit() or len(rnc) not in (9, 11):
            raise ValueError('RNC de emisor inválido.')
        path = Path(settings.LOCAL_XML_TRUST_DIR) / f'{rnc}-{fingerprint}.pem'
        try:
            certificado_confiable = x509.load_pem_x509_certificate(path.read_bytes())
        except (OSError, ValueError) as error:
            raise ValueError('Certificado no registrado en la confianza de la entidad local.') from error
    if certificado_confiable.fingerprint(hashes.SHA256()) != cert.fingerprint(hashes.SHA256()):
        raise ValueError('El certificado no coincide con el certificado de confianza.')
    fechas = root.findall('FechaHoraFirma')
    try:
        if len(fechas) != 1:
            raise ValueError()
        fecha = datetime.strptime(fechas[0].text, '%d-%m-%Y %H:%M:%S').replace(tzinfo=ZoneInfo('America/Santo_Domingo'))
        if fecha > datetime.now(timezone.utc) + timedelta(minutes=5) or not cert.not_valid_before_utc <= fecha <= cert.not_valid_after_utc:
            raise ValueError()
    except (ValueError, TypeError) as error:
        raise ValueError('Fecha de firma ausente, inválida o fuera de vigencia.') from error
    config = SignatureConfiguration(require_x509=True, location='./', expect_references=1,
                                    signature_methods=frozenset({SignatureMethod.RSA_SHA256}),
                                    digest_algorithms=frozenset({DigestAlgorithm.SHA256}),
                                    default_reference_c14n_method=C14N)
    try:
        result = XMLVerifier().verify(root, x509_cert=certificado_confiable, expect_config=config)
        if result.signed_xml.tag != 'ECF':
            raise ValueError('La firma no cubre el documento ECF.')
    except (SignXMLException, ValueError, etree.LxmlError) as error:
        raise ValueError('Firma XML-DSig inválida o documento alterado.') from error
    return metadatos(cert, fechas[0].text)
