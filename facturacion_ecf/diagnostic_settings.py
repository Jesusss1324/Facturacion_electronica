"""Perfil explícito para pruebas históricas del panel técnico, fuera del producto."""
import os
os.environ['FACTURACION_DIAGNOSTICO_MOCK']='1'
from .settings import *
LOCAL_ENTITY_MANAGED=False
LOCAL_ENTITY_ADMIN_ENABLED=True
