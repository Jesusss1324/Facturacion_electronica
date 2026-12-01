"""Alta explícita de certificados de desarrollo y confianza pública local."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.conf import settings

from .signature import comprobar_certificado


def confiar_certificado(cert_pem, rnc):
    cert = x509.load_pem_x509_certificate(cert_pem)
    comprobar_certificado(cert, rnc)
    if not rnc.isascii() or not rnc.isdigit() or len(rnc) not in (9, 11):
        raise ValueError('RNC inválido para registrar confianza local.')
    directory = Path(settings.LOCAL_XML_TRUST_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{rnc}-{cert.fingerprint(hashes.SHA256()).hex()}.pem'
    with path.open('wb') as stream:
        stream.write(cert.public_bytes(serialization.Encoding.PEM))
    return path


def crear_certificado(rnc):
    if not rnc.isascii() or not rnc.isdigit() or len(rnc) not in (9, 11):
        raise ValueError('Indica un RNC/cédula de 9 u 11 dígitos.')
    directory = Path(settings.LOCAL_XML_SIGNING_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    paths = [directory / name for name in ('clave.pem', 'certificado.pem', 'clave.password')]
    if any(p.exists() for p in paths):
        raise ValueError('Ya existe material de firma. No se sobrescribe; usa otro LOCAL_XML_SIGNING_DIR para renovar.')
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'e-CF Desarrollo local'),
                         x509.NameAttribute(NameOID.SERIAL_NUMBER, rnc)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
                encipher_only=False, decipher_only=False), critical=True).sign(key, hashes.SHA256()))
    password = secrets.token_urlsafe(48).encode('ascii')
    contents = [key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.BestAvailableEncryption(password)),
                cert.public_bytes(serialization.Encoding.PEM), password]
    created = []
    try:
        for path, content in zip(paths, contents):
            with path.open('xb') as stream:
                created.append(path)
                path.chmod(0o600)
                stream.write(content)
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return paths[1]
