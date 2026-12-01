"""Configuración del ejecutable: loopback, recursos empacados y DEBUG desactivado."""
from .settings import *
import sys

DEBUG = False
ALLOWED_HOSTS = ['127.0.0.1', 'localhost']
STATIC_ROOT = BASE_DIR / 'desktop_static' if getattr(sys, 'frozen', False) else BASE_DIR / 'build' / 'desktop' / 'resources' / 'desktop_static'
LOGGING_CONFIG = None  # El lanzador configura archivos rotativos antes de cargar Django.
LOCAL_ENTITY_MANAGED = True
LOCAL_ENTITY_ADMIN_ENABLED = False

