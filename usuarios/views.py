from datetime import timedelta
from hashlib import sha256
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .audit import registrar
from .forms import InicioSesionForm, CrearUsuarioForm, PrimerAdministradorForm, EditarUsuarioForm
from .models import Usuario, IntentoAcceso


class InicioSesionView(LoginView):
    template_name = 'usuarios/login.html'
    authentication_form = InicioSesionForm
    redirect_authenticated_user = True

    def get_success_url(self):
        from django.conf import settings
        from frontend_data.installation import company_setup_required
        if getattr(settings,'LOCAL_ENTITY_MANAGED',True) and company_setup_required():
            return str(reverse_lazy('core:configuracion'))
        return super().get_success_url()

    def post(self, request, *args, **kwargs):
        identity = request.POST.get('username', '')[:150].casefold()
        key = sha256((request.META.get('REMOTE_ADDR', '')+'|'+identity).encode()).hexdigest()
        with transaction.atomic():
            now = timezone.now()
            attempt, _ = IntentoAcceso.objects.get_or_create(clave=key, defaults={'inicio': now})
            if now - attempt.inicio >= timedelta(minutes=10):
                attempt.fallos, attempt.inicio = 0, now
            if attempt.fallos >= 5:
                response = HttpResponse('Demasiados intentos. Espera diez minutos antes de intentar de nuevo.', status=429)
                response['Retry-After'] = str(max(1, int((attempt.inicio+timedelta(minutes=10)-now).total_seconds())))
                return response
            form = self.get_form()
            if form.is_valid():
                attempt.delete()
                response = self.form_valid(form)
                registrar(request, 'Inicio de sesión')
                return response
            attempt.fallos += 1
            attempt.save()
            return self.form_invalid(form)


@require_http_methods(['GET', 'POST'])
def configurar(request):
    with transaction.atomic():
        if Usuario.objects.exists():
            return redirect('usuarios:login')
        form = PrimerAdministradorForm(request.POST or None)
        if request.method == 'POST' and form.is_valid():
            user = form.save(commit=False)
            user.rol = Usuario.Rol.ADMIN
            user.save()
            from django.conf import settings
            if getattr(settings, 'LOCAL_ENTITY_MANAGED', True):
                from frontend_data.models import ConfiguracionEmisor
                company = ConfiguracionEmisor.objects.select_for_update().get(pk='principal')
                company.datos['_configuracion_inicio_pendiente'] = True
                company.save(update_fields=['datos'])
            login(request, user)
            registrar(request, 'Primer administrador creado', user.username)
            return redirect('core:configuracion')
    return render(request, 'usuarios/configuracion_inicio.html', {'form': form, 'paso': 1})


@require_http_methods(['GET'])
def listado(request):
    return render(request, 'usuarios/listado.html', {'cuentas': Usuario.objects.order_by('username')})


@require_http_methods(['GET', 'POST'])
def crear(request):
    form = CrearUsuarioForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            user = form.save()
            registrar(request, 'Usuario creado', user.username, {'rol': user.rol})
        messages.success(request, 'Cuenta creada.')
        return redirect('usuarios:listado')
    return render(request, 'usuarios/form.html', {'form': form, 'titulo': 'Crear usuario'})


@require_http_methods(['GET', 'POST'])
def editar(request, pk):
    with transaction.atomic():
        user = get_object_or_404(Usuario.objects.select_for_update(), pk=pk)
        if (user.is_superuser or user.is_staff) and not request.user.is_superuser:
            raise PermissionDenied('Las cuentas del panel de Django sólo pueden administrarse por un superusuario.')
        old = {'rol': user.rol, 'is_active': user.is_active}
        form = EditarUsuarioForm(request.POST or None, instance=user, initial={'version': user.session_version})
        if request.method == 'POST' and form.is_valid():
            data = form.cleaned_data
            if data['version'] != user.session_version:
                form.add_error(None, 'La cuenta cambió en otra sesión. Recarga antes de guardar.')
            elif user.pk == request.user.pk and (not data['is_active'] or (not user.is_superuser and data['rol'] != 'admin')):
                form.add_error(None, 'No puedes desactivar tu cuenta ni quitarte el rol de administrador.')
            elif (old['is_active'] and (old['rol'] == 'admin' or user.is_superuser)
                  and (not data['is_active'] or (data['rol'] != 'admin' and not user.is_superuser))
                  and not Usuario.objects.exclude(pk=pk).filter(is_active=True).filter(Q(rol='admin') | Q(is_superuser=True)).exists()):
                form.add_error(None, 'Debe quedar al menos un administrador activo.')
            else:
                if data['nueva_password']:
                    user.set_password(data['nueva_password'])
                user.session_version += 1
                user.save()
                registrar(request, 'Usuario actualizado; sesiones revocadas', user.username,
                          {'antes': old, 'despues': {'rol': user.rol, 'is_active': user.is_active},
                           'cambio_password': bool(data['nueva_password'])})
                if user.pk == request.user.pk:
                    update_session_auth_hash(request, user)
                messages.success(request, 'Cuenta actualizada. Se revocaron sus otras sesiones.')
                return redirect('usuarios:listado')
    return render(request, 'usuarios/form.html', {'form': form, 'titulo': f'Editar usuario: {user.username}'})


class CambiarPasswordView(PasswordChangeView):
    template_name = 'usuarios/form.html'
    success_url = reverse_lazy('usuarios:password_done')
    extra_context = {'titulo': 'Cambiar mi contraseña'}

    def form_valid(self, form):
        response = super().form_valid(form)
        registrar(self.request, 'Contraseña propia actualizada')
        return response
