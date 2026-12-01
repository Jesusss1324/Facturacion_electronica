"""Respaldo cifrado y recuperación verificada en una instalación nueva."""
import base64
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import struct
import tempfile
import time
from uuid import UUID
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile

from cryptography import x509
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from django.conf import settings

MAGIC = b'ECFBKP1\n'
MAX_ARCHIVE = 256 * 1024 * 1024
MAX_CONTENT = 512 * 1024 * 1024
DB_NAMES = ('facturacion.sqlite3', 'entidad.sqlite3')
SIGN_NAMES = ('clave.pem', 'clave.password', 'certificado.pem')


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def _connection(path, mode='ro', timeout=5):
    con = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=' + mode, uri=True, timeout=timeout)
    con.row_factory = sqlite3.Row
    return con


def migration_fingerprint():
    from django.db.migrations.loader import MigrationLoader
    digest = sha256()
    for key, migration in sorted(MigrationLoader(None).disk_migrations.items()):
        import inspect
        digest.update('/'.join(key).encode())
        digest.update(Path(inspect.getfile(type(migration))).read_bytes())
    return digest.hexdigest()


def _key(password, salt):
    if isinstance(password, str):
        password = password.encode('utf-8')
    if len(password) < 16 or len(password) > 4096:
        raise ValueError('La clave del respaldo debe tener entre 16 y 4096 bytes.')
    return Scrypt(salt=salt, length=32, n=32768, r=8, p=1).derive(password)


def encrypt(raw, password):
    salt, nonce = os.urandom(16), os.urandom(12)
    header = _json({'formato': 1, 'cifrado': 'AES-256-GCM', 'kdf': 'scrypt-32768-8-1',
                    'salt': base64.b64encode(salt).decode(), 'nonce': base64.b64encode(nonce).decode()})
    aad = MAGIC + struct.pack('>I', len(header)) + header
    return aad + AESGCM(_key(password, salt)).encrypt(nonce, raw, aad)


def decrypt(raw, password):
    try:
        if len(raw) > MAX_ARCHIVE or not raw.startswith(MAGIC):
            raise ValueError()
        size = struct.unpack('>I', raw[len(MAGIC):len(MAGIC)+4])[0]
        if not 1 <= size <= 4096:
            raise ValueError()
        end = len(MAGIC) + 4 + size
        header = json.loads(raw[len(MAGIC)+4:end])
        if (header['formato'], header['cifrado'], header['kdf']) != (1, 'AES-256-GCM', 'scrypt-32768-8-1'):
            raise ValueError()
        salt, nonce = (base64.b64decode(header[k], validate=True) for k in ('salt', 'nonce'))
        if len(salt) != 16 or len(nonce) != 12:
            raise ValueError()
        return AESGCM(_key(password, salt)).decrypt(nonce, raw[end:], raw[:end])
    except (InvalidTag, ValueError, KeyError, TypeError, struct.error) as error:
        raise ValueError('Clave incorrecta, formato no compatible o respaldo alterado.') from error


def _materials():
    """Lista cerrada; no copia logs, respaldos previos ni otros archivos privados."""
    result = {}
    token = Path(settings.LOCAL_ENTITY_TOKEN_FILE)
    if not token.is_file() or token.is_symlink():
        raise ValueError('Falta la credencial de integración de la entidad.')
    result['entidad-api.key'] = token.read_bytes()
    if len(result['entidad-api.key'].strip()) < 32:
        raise ValueError('La credencial de integración no es válida.')
    signing = Path(settings.LOCAL_XML_SIGNING_DIR)
    exists = [(signing / n).exists() for n in SIGN_NAMES]
    if any(exists) and not all(exists):
        raise ValueError('Material de firma incompleto; no se publica un respaldo parcial.')
    if all(exists):
        for name in SIGN_NAMES:
            path = signing / name
            if path.is_symlink() or not path.is_file():
                raise ValueError('Material de firma con ruta no admitida.')
            result['firma/' + name] = path.read_bytes()
    trust = Path(settings.LOCAL_XML_TRUST_DIR)
    if trust.is_symlink() or signing.is_symlink():
        raise ValueError('No se respaldan directorios de certificados enlazados.')
    for path in sorted(trust.glob('*.pem')):
        if path.is_symlink() or not path.is_file() or not re.fullmatch(r'[0-9]{9,11}-[0-9a-f]{64}\.pem', path.name):
            raise ValueError('Certificado de confianza con nombre o ruta no admitidos.')
        result['confianza/' + path.name] = path.read_bytes()
    return result


def _validate_materials(files):
    if len(files.get('entidad-api.key', b'').strip()) < 32:
        raise ValueError('Falta una credencial de integración válida.')
    present = ['firma/' + n in files for n in SIGN_NAMES]
    if any(present) and not all(present):
        raise ValueError('Material de firma incompleto.')
    if all(present):
        try:
            key = serialization.load_pem_private_key(files['firma/clave.pem'], password=files['firma/clave.password'])
            cert = x509.load_pem_x509_certificate(files['firma/certificado.pem'])
            fmt, typ = serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
            if key.public_key().public_bytes(fmt, typ) != cert.public_key().public_bytes(fmt, typ):
                raise ValueError()
        except (ValueError, TypeError) as error:
            raise ValueError('La clave privada, contraseña y certificado no corresponden.') from error
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import NameOID
    for name, raw in files.items():
        if name.startswith('confianza/'):
            cert = x509.load_pem_x509_certificate(raw)
            subjects = cert.subject.get_attributes_for_oid(NameOID.SERIAL_NUMBER)
            if len(subjects) != 1 or Path(name).name != subjects[0].value + '-' + cert.fingerprint(hashes.SHA256()).hex() + '.pem':
                raise ValueError('El certificado público no coincide con su identificación de confianza.')


def validate_databases(root):
    """Integridad SQL, documentos, reservas y referencias entre ambas bases."""
    summary = {}
    from django.db.migrations.loader import MigrationLoader
    expected_migrations = set(MigrationLoader(None).disk_migrations)
    with ExitStack() as stack:
        main, entity = [stack.enter_context(closing(_connection(root / n))) for n in DB_NAMES]
        for name, con in zip(DB_NAMES, (main, entity)):
            if [r[0] for r in con.execute('PRAGMA integrity_check')] != ['ok'] or con.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Fallo de integridad SQLite: ' + name)
            applied = {(r['app'], r['name']) for r in con.execute('SELECT app, name FROM django_migrations')}
            # El router sólo materializa tablas de dgii_mock en la entidad.
            required = {m for m in expected_migrations if (m[0] == 'dgii_mock') == (name == 'entidad.sqlite3')}
            if required - applied or applied - expected_migrations:
                raise ValueError('Las migraciones de la base no corresponden a este software: ' + name)
        invoices = {r['id']: r for r in main.execute('SELECT * FROM frontend_data_facturaregistro')}
        operations = list(main.execute('SELECT * FROM frontend_data_operacionemision'))
        sequences = {r['tipo_ecf']: r for r in main.execute('SELECT * FROM frontend_data_secuencialocal')}
        receipts = {r['track_id']: r for r in entity.execute('SELECT * FROM dgii_mock_recepcionlocal')}
        maximum = {tipo: 0 for tipo in sequences}
        for invoice in invoices.values():
            match = re.fullmatch(r'E(31|32)([0-9]{10})', invoice['e_ncf'])
            if match:
                maximum[match[1]] = max(maximum.get(match[1], 0), int(match[2]))
        for op in operations:
            factura = invoices[op['factura_id']]
            if (op['e_ncf'] != factura['e_ncf'] or op['borrador_id'] != factura['borrador_id']
                    or op['secuencia_id'] != factura['tipo_ecf'] or op['e_ncf'] != f"E{op['secuencia_id']}{op['numero']:010d}"):
                raise ValueError('Reserva, borrador y factura no corresponden.')
            maximum[op['secuencia_id']] = max(maximum.get(op['secuencia_id'], 0), op['numero'])
            if (op['xml'] and sha256(op['xml'].encode()).hexdigest() != op['xml_sha256']) or (not op['xml'] and op['xml_sha256']):
                raise ValueError('Huella del XML de emisión inconsistente.')
            if factura['track_id'] and op['estado'] != 'conflicto':
                try:
                    receipt = receipts[UUID(factura['track_id']).hex]
                except (KeyError, ValueError) as error:
                    raise ValueError('Falta una recepción identificada por TrackId.') from error
                if receipt['encf'] != op['e_ncf'] or receipt['sha256'] != op['xml_sha256']:
                    raise ValueError('La recepción no corresponde al XML de emisión.')
        for receipt in receipts.values():
            raw = receipt['xml'].encode('utf-8')
            # El receptor admite BOM UTF-8 y lo elimina al guardar el texto.
            if receipt['sha256'] not in (sha256(raw).hexdigest(), sha256(b'\xef\xbb\xbf'+raw).hexdigest()):
                raise ValueError('Huella del XML recibido inconsistente.')
        for tipo, maximo in maximum.items():
            if tipo not in sequences or sequences[tipo]['siguiente'] <= maximo:
                raise ValueError('El contador permitiría reutilizar una secuencia: E' + tipo)
        summary = {'facturas': len(invoices), 'operaciones': len(operations), 'recepciones': len(receipts),
                   'siguientes': {tipo: r['siguiente'] for tipo, r in sequences.items()}}
    return summary


def _configuration():
    return {'SECRET_KEY': settings.SECRET_KEY, 'LOCAL_ENTITY_URL': settings.LOCAL_ENTITY_URL,
            'LOCAL_VERIFICATION_BASE_URL': settings.LOCAL_VERIFICATION_BASE_URL}


def create_backup(destination, password, *, lock_timeout=10):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError('El archivo de destino ya existe; no se sobrescribe.')
    sources = [Path(settings.DATABASES[alias]['NAME']).resolve() for alias in ('default', 'entidad')]
    if len(set(sources)) != 2 or not all(p.is_file() and not p.is_symlink() for p in sources):
        raise ValueError('Se requieren dos bases SQLite inicializadas e independientes.')
    private = Path(settings.LOCAL_ENTITY_TOKEN_FILE).resolve().parent
    private.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.respaldo-', dir=private) as temporary:
        root = Path(temporary)
        root.chmod(0o700)
        start = time.monotonic()
        with ExitStack() as stack:
            # Bloquear ambos escritores antes de tomar las dos instantáneas.
            # La copia usa conexiones lectoras distintas de las que guardan el bloqueo.
            for source in sources:
                guard = stack.enter_context(closing(_connection(source, 'rw', timeout=lock_timeout)))
                guard.execute('BEGIN IMMEDIATE')
            material = _materials()
            config = _configuration()
            for source, name in zip(sources, DB_NAMES):
                reader = stack.enter_context(closing(_connection(source)))
                writer = stack.enter_context(closing(sqlite3.connect(root / name)))
                def progress(status, remaining, total):
                    if time.monotonic() - start > 30:
                        raise ValueError('Tiempo de respaldo agotado; no se publica una copia parcial.')
                reader.backup(writer, pages=128, progress=progress, sleep=.05)
            if material != _materials() or config != _configuration():
                raise ValueError('Cambió el material de configuración durante el respaldo. Reintenta sin editarlo.')
        summary = validate_databases(root)
        _validate_materials(material)
        if sum((root / n).stat().st_size for n in DB_NAMES) + sum(map(len, material.values())) > MAX_CONTENT:
            raise ValueError('El contenido supera el tamaño admitido.')
        files = {name: (root / name).read_bytes() for name in DB_NAMES}
        files.update(material)
        files['configuracion.json'] = _json(config)
        if len(files) + 1 > 1000:
            raise ValueError('Demasiados archivos de certificados para este formato de respaldo.')
        manifest = {'formato': 1, 'creado_utc': datetime.now(timezone.utc).isoformat(),
                    'migraciones_sha256': migration_fingerprint(), 'resumen': summary,
                    'archivos': {name: {'bytes': len(raw), 'sha256': sha256(raw).hexdigest()} for name, raw in files.items()}}
        archive = BytesIO()
        with ZipFile(archive, 'w', ZIP_DEFLATED) as zipfile:
            for name, raw in files.items():
                zipfile.writestr(name, raw)
            zipfile.writestr('manifiesto.json', _json(manifest))
        raw = encrypt(archive.getvalue(), password)
        if len(raw) > MAX_ARCHIVE:
            raise ValueError('El respaldo supera el tamaño admitido.')
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Publicación sin sobrescribir un archivo concurrente. Nunca hay una copia en claro.
        try:
            with destination.open('xb') as output:
                destination.chmod(0o600)
                output.write(raw)
                output.flush()
                os.fsync(output.fileno())
        except FileExistsError as error:
            raise ValueError('El archivo de destino ya existe.') from error
        except OSError:
            destination.unlink(missing_ok=True)
            raise
    return manifest


def _allowed(name):
    if name in (*DB_NAMES, 'configuracion.json', 'entidad-api.key', 'manifiesto.json'):
        return True
    return name in {'firma/' + n for n in SIGN_NAMES} or bool(re.fullmatch(r'confianza/[0-9]{9,11}-[0-9a-f]{64}\.pem', name))


def _unpack_content(source, password, root):
    source = Path(source)
    if source.stat().st_size > MAX_ARCHIVE:
        raise ValueError('El respaldo supera el tamaño admitido.')
    raw = decrypt(source.read_bytes(), password)
    with ZipFile(BytesIO(raw)) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or len(names) > 1000 or sum(i.file_size for i in archive.infolist()) > MAX_CONTENT:
            raise ValueError('Contenido duplicado o demasiado grande.')
        if not all(_allowed(n) and not PurePosixPath(n).is_absolute() for n in names):
            raise ValueError('El respaldo contiene una ruta no admitida.')
        manifest = json.loads(archive.read('manifiesto.json'))
        if manifest.get('formato') != 1 or manifest.get('migraciones_sha256') != migration_fingerprint():
            raise ValueError('Versión de respaldo o migraciones no compatible con este software.')
        if set(names) != set(manifest['archivos']) | {'manifiesto.json'}:
            raise ValueError('El manifiesto no corresponde a los archivos.')
        if not {*DB_NAMES, 'configuracion.json', 'entidad-api.key'}.issubset(names):
            raise ValueError('Respaldo incompleto.')
        files = {}
        for name in manifest['archivos']:
            content = archive.read(name)
            record = manifest['archivos'][name]
            if len(content) != record['bytes'] or sha256(content).hexdigest() != record['sha256']:
                raise ValueError('Archivo alterado o incompleto: ' + name)
            path = root / name
            path.resolve().relative_to(root.resolve())
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as output:
                path.chmod(0o600)
                output.write(content)
            files[name] = content
        _validate_materials(files)
        summary = validate_databases(root)
        if summary != manifest['resumen']:
            raise ValueError('Los registros no corresponden al resumen del respaldo.')
        config = json.loads(files['configuracion.json'])
        if set(config) != {'SECRET_KEY', 'LOCAL_ENTITY_URL', 'LOCAL_VERIFICATION_BASE_URL'} or not all(isinstance(v, str) for v in config.values()):
            raise ValueError('Configuración de instalación no válida.')
        return manifest, config


def _unpack(source, password, root):
    try:
        return _unpack_content(source, password, root)
    except (KeyError, TypeError, AttributeError, sqlite3.Error, BadZipFile, UnicodeError, NotImplementedError) as error:
        raise ValueError('Contenido incompleto, alterado o incompatible en el respaldo.') from error


def verify_backup(source, password):
    private = Path(settings.LOCAL_ENTITY_TOKEN_FILE).resolve().parent
    private.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.verificar-', dir=private) as tmp:
        root = Path(tmp)
        root.chmod(0o700)
        manifest, _ = _unpack(source, password, root)
        return manifest


def prevent_known_rollback(root):
    """No retroceder contadores si la instalación de origen aún es consultable."""
    current_db = Path(settings.DATABASES['default']['NAME'])
    current_token = Path(settings.LOCAL_ENTITY_TOKEN_FILE)
    if not current_db.is_file() or not current_token.is_file():
        return
    if current_db.resolve() == (root/'facturacion.sqlite3').resolve():
        return
    if current_token.read_bytes() != (root/'entidad-api.key').read_bytes():
        return
    with closing(_connection(current_db)) as current, closing(_connection(root/'facturacion.sqlite3')) as restored:
        counters = {r['tipo_ecf']: r['siguiente'] for r in restored.execute('SELECT * FROM frontend_data_secuencialocal')}
        for row in current.execute('SELECT * FROM frontend_data_secuencialocal'):
            if row['siguiente'] > counters.get(row['tipo_ecf'], 0):
                raise ValueError('El respaldo es anterior a contadores conocidos de esta instalación. Concilia las emisiones posteriores antes de restaurar.')


def restore_backup(source, destination, password):
    target = Path(destination).resolve()
    if target.exists():
        raise ValueError('La restauración requiere una carpeta nueva; no sustituye instalaciones existentes.')
    target.parent.mkdir(parents=True, exist_ok=True)
    # Toda validación sucede en el directorio temporal antes de crear el destino.
    with tempfile.TemporaryDirectory(prefix='.restaurar-', dir=target.parent) as tmp:
        stage = Path(tmp)
        stage.chmod(0o700)
        manifest, config = _unpack(source, password, stage)
        prevent_known_rollback(stage)
        created = []
        reserved = False
        try:
            target.mkdir(mode=0o700, exist_ok=False)
            reserved = True
            for name in manifest['archivos']:
                path = target / name
                path.resolve().relative_to(target)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as output:
                    created.append(path)
                    path.chmod(0o600)
                    output.write((stage / name).read_bytes())
            installation = {'formato': 1, 'creado_utc': manifest['creado_utc'],
                            'migraciones_sha256': manifest['migraciones_sha256'],
                            'resumen': manifest['resumen'], 'configuracion_original': config}
            # Esta marca sólo aparece al completar la restauración.
            path = target / 'instalacion.json'
            with path.open('xb') as output:
                created.append(path)
                path.chmod(0o600)
                output.write(_json(installation))
        except Exception:
            if reserved:
                target.resolve().relative_to(target.parent.resolve())
                for path in reversed(created):
                    path.unlink(missing_ok=True)
                for folder in sorted((p for p in target.rglob('*') if p.is_dir()), reverse=True):
                    try:
                        folder.rmdir()
                    except OSError:
                        pass
                try:
                    target.rmdir()
                except OSError:
                    pass
            raise
    return manifest


def restored_environment(directory, app_port, entity_port):
    root = Path(directory).resolve()
    installation = json.loads((root / 'instalacion.json').read_bytes())
    if installation.get('formato') != 1 or installation.get('migraciones_sha256') != migration_fingerprint():
        raise ValueError('Instalación restaurada no compatible.')
    if not 1024 <= app_port <= 65535 or not 1024 <= entity_port <= 65535 or app_port == entity_port:
        raise ValueError('Indica dos puertos locales diferentes entre 1024 y 65535.')
    for name in (*DB_NAMES, 'entidad-api.key'):
        if not (root / name).is_file() or (root / name).is_symlink():
            raise ValueError('Falta un archivo de la instalación restaurada.')
        (root / name).resolve().relative_to(root)
    for name in ('firma', 'confianza'):
        if (root / name).is_symlink():
            raise ValueError('No se admiten directorios privados enlazados.')
    return dict(os.environ, FACTURACION_DB=str(root / DB_NAMES[0]), ENTIDAD_DB=str(root / DB_NAMES[1]),
                LOCAL_ENTITY_TOKEN_FILE=str(root / 'entidad-api.key'), LOCAL_XML_SIGNING_DIR=str(root / 'firma'),
                LOCAL_XML_TRUST_DIR=str(root / 'confianza'), LOCAL_ENTITY_URL=f'http://127.0.0.1:{entity_port}',
                LOCAL_VERIFICATION_BASE_URL=f'http://127.0.0.1:{app_port}',
                DJANGO_SECRET_KEY=installation['configuracion_original']['SECRET_KEY'],
                DJANGO_SETTINGS_MODULE='facturacion_ecf.settings')
