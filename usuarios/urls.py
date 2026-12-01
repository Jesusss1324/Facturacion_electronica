from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import InicioSesionView
from . import views
from django.views.generic import TemplateView

app_name = 'usuarios'

urlpatterns = [
    path('configurar/', views.configurar, name='configurar'),
    path('usuarios/', views.listado, name='listado'),
    path('usuarios/nuevo/', views.crear, name='crear'),
    path('usuarios/<int:pk>/editar/', views.editar, name='editar'),
    path('password/', views.CambiarPasswordView.as_view(), name='password'),
    path('password/listo/', TemplateView.as_view(template_name='usuarios/password_done.html'), name='password_done'),
    path('iniciar-sesion/', InicioSesionView.as_view(), name='login'),
    path('cerrar-sesion/', LogoutView.as_view(), name='logout'),
]
