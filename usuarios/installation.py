"""Secreto aleatorio de la instalación, persistente y fuera del repositorio."""
from pathlib import Path
import secrets
import time


def installation_secret(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/'django-secret.key'
    try:
        with path.open('x', encoding='ascii') as output:
            path.chmod(0o600)
            output.write(secrets.token_urlsafe(64))
    except FileExistsError:
        pass
    # Otro proceso puede haber reservado el archivo y estar terminando la escritura.
    for _ in range(10):
        secret = path.read_text(encoding='ascii').strip()
        if len(secret) >= 64:
            break
        time.sleep(.1)
    if len(secret) < 64:
        raise ValueError('Secreto de instalación incompleto. Revisa django-secret.key antes de arrancar.')
    return secret
