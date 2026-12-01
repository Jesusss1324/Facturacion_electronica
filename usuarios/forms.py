from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.password_validation import validate_password
from .models import Usuario


class InicioSesionForm(AuthenticationForm):
    error_messages = {
        'invalid_login': 'Usuario o contraseña incorrectos.',
        'inactive': 'Usuario o contraseña incorrectos.',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Usuario'
        self.fields['username'].error_messages['required'] = 'Ingresa tu usuario.'
        self.fields['password'].label = 'Contraseña'
        self.fields['password'].error_messages['required'] = 'Ingresa tu contraseña.'
        self.fields['username'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Ingresa tu usuario',
            'autocomplete': 'username',
            'autocapitalize': 'none',
            'spellcheck': 'false',
        })
        self.fields['password'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Ingresa tu contraseña',
            'autocomplete': 'current-password',
        })


class CrearUsuarioForm(UserCreationForm):
    class Meta:
        model = Usuario
        fields = ('username', 'first_name', 'last_name', 'email', 'rol')


class PrimerAdministradorForm(CrearUsuarioForm):
    class Meta(CrearUsuarioForm.Meta):
        fields = ('username', 'first_name', 'last_name', 'email')


class EditarUsuarioForm(forms.ModelForm):
    nueva_password = forms.CharField(label='Nueva contraseña (opcional)', required=False,
                                    widget=forms.PasswordInput, strip=False)
    confirmar_password = forms.CharField(label='Confirmar nueva contraseña', required=False,
                                        widget=forms.PasswordInput, strip=False)
    version = forms.IntegerField(widget=forms.HiddenInput)

    class Meta:
        model = Usuario
        fields = ('first_name', 'last_name', 'email', 'rol', 'is_active')

    def clean(self):
        data = super().clean()
        password = data.get('nueva_password')
        if password != data.get('confirmar_password'):
            self.add_error('confirmar_password', 'Las contraseñas no coinciden.')
        if password:
            validate_password(password, self.instance)
        return data
