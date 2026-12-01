from django.utils import timezone
from frontend_data.models import EventoRegistro


def registrar(request, titulo, referencia='', cambios=None):
    user = request.user
    EventoRegistro.objects.create(timestamp=timezone.now(),
        usuario=user.get_username() if user.is_authenticated else 'Anónimo',
        tipo_usuario=user.get_rol_display() if user.is_authenticated else 'Sin sesión',
        modulo='sistema', modulo_display='Administración del sistema', titulo=titulo,
        descripcion=titulo, referencia_tipo='sistema', referencia_codigo=str(referencia)[:100],
        resultado='correcto', resultado_display='Registrado', ip=request.META.get('REMOTE_ADDR', '')[:45],
        detalles_tecnicos=cambios or {})
