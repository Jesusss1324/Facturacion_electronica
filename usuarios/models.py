from django.contrib.auth.models import AbstractUser
from django.db import models


class Usuario(AbstractUser):
    class Rol(models.TextChoices):
        EMISOR = 'emisor', 'Emisor'
        RECEPTOR = 'receptor', 'Consulta'
        ADMIN = 'admin', 'Administrador'

    rol = models.CharField(max_length=10, choices=Rol.choices, default=Rol.EMISOR)
    session_version = models.PositiveIntegerField(default=0, editable=False)

    def _get_session_auth_hash(self, secret=None):
        from django.utils.crypto import salted_hmac
        return salted_hmac('usuarios.session', f'{self.password}:{self.session_version}', secret=secret,
                           algorithm='sha256').hexdigest()

    def get_rol_display(self):
        return 'Administrador' if self.is_superuser else dict(self.Rol.choices).get(self.rol, self.rol)

    def __str__(self):
        return f"{self.username} ({self.get_rol_display()})"


class IntentoAcceso(models.Model):
    clave = models.CharField(max_length=64, primary_key=True)
    fallos = models.PositiveIntegerField(default=0)
    inicio = models.DateTimeField()
