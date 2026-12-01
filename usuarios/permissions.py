"""Política única para vistas, descargas y acciones HTTP de la aplicación."""
from django.contrib.auth.views import redirect_to_login
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin


def es_admin(user):
    return user.is_authenticated and user.is_active and (user.is_superuser or user.rol == 'admin')


def puede_emitir(user):
    return user.is_authenticated and user.is_active and (es_admin(user) or user.rol == 'emisor')


def permitido(user, view_name, method='GET'):
    if view_name in {'usuarios:login', 'usuarios:configurar', 'comprobantes:verificar', 'core:index'}:
        return True
    if not user.is_authenticated or not user.is_active:
        return False
    namespace, _, name = view_name.partition(':')
    if namespace == 'usuarios':
        return name in {'logout', 'password', 'password_done'} or es_admin(user)
    if namespace == 'core' and name == 'configuracion':
        return es_admin(user)
    if namespace == 'bitacora':
        return es_admin(user)
    if namespace == 'clientes' and (name in {'crear', 'editar', 'cambiar_estado'} or method not in {'GET', 'HEAD', 'OPTIONS'}):
        return puede_emitir(user)
    if namespace == 'comprobantes' and name in {'nueva', 'tipo', 'cliente', 'datos', 'items', 'totales', 'revision', 'emitir', 'reanudar_operacion'}:
        return puede_emitir(user)
    return user.rol in {'admin', 'emisor', 'receptor'} or user.is_superuser


class PermisosMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        match = request.resolver_match
        if match and match.app_name in {'usuarios', 'core', 'clientes', 'comprobantes', 'bitacora'} and match.view_name != 'comprobantes:verificar':
            if 'no-store' not in response.get('Cache-Control', ''):
                response['Cache-Control'] = 'private, no-store'
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not match or match.app_name not in {'usuarios', 'core', 'clientes', 'comprobantes', 'bitacora'}:
            return
        if match.view_name != 'comprobantes:verificar' and not request.user.is_authenticated:
            from .models import Usuario
            if not Usuario.objects.exists() and match.view_name != 'usuarios:configurar':
                return redirect('usuarios:configurar')
        if permitido(request.user, match.view_name, request.method):
            if (es_admin(request.user) and getattr(settings, 'LOCAL_ENTITY_MANAGED', True)
                    and match.view_name not in {'usuarios:login', 'usuarios:logout',
                                               'usuarios:configurar', 'core:configuracion',
                                               'comprobantes:verificar'}):
                from frontend_data.installation import company_setup_required
                if company_setup_required():
                    return redirect('core:configuracion')
            return
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        raise PermissionDenied('Tu perfil no tiene permiso para esta acción.')
