"""Cuentas SQL exclusivas para las pruebas heredadas de interfaz."""
from django.test import TestCase, override_settings
from .models import Usuario


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AuthenticatedTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Usuario.objects.create_user(username='user', password='1234', rol='admin')
