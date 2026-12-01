from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Usuario

@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('Perfil de facturación', {'fields': ('rol',)}),)

    def save_model(self, request, obj, form, change):
        if change:
            obj.session_version += 1
        super().save_model(request, obj, form, change)
