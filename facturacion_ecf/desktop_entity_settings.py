"""Entidad local dentro del ejecutable, con sesión independiente de facturación."""
from .desktop_settings import *

ENTITY_MODE = True
ROOT_URLCONF = 'dgii_mock.urls'
SESSION_COOKIE_NAME = 'entidad_sessionid'
CSRF_COOKIE_NAME = 'entidad_csrftoken'
# La entidad no escribe sesiones en la base principal de facturación.
SESSION_ENGINE = 'django.contrib.sessions.backends.signed_cookies'
MIDDLEWARE = [m for m in MIDDLEWARE if m != 'usuarios.permissions.PermisosMiddleware']
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
