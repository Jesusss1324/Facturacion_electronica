"""Primer inicio y reanudacion con datos y certificados aislados de la instalacion."""
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.test import Client, TestCase, override_settings

from frontend_data.installation import company_setup_required
from frontend_data.models import ConfiguracionEmisor, SecuenciaLocal
from .models import Usuario


@override_settings(LOCAL_ENTITY_MANAGED=True, LOCAL_ENTITY_ENABLED=False)
class ConfiguracionInicioTests(TestCase):
    credentials = {'username': 'propietario', 'password': 'Cuenta-inicial!87263'}

    def setUp(self):
        self.config = ConfiguracionEmisor.objects.get(pk='principal')
        self.original_company = dict(self.config.datos)
        self.config.datos = {}
        self.config.save()
        root = Path(settings.BASE_DIR) / 'tmp'
        root.mkdir(exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        override = override_settings(LOCAL_XML_SIGNING_DIR=self.directory / 'firma',
                                     LOCAL_XML_TRUST_DIR=self.directory / 'confianza')
        override.enable()
        self.addCleanup(override.disable)

    def create_admin(self):
        response = self.client.post('/acceso/configurar/', {
            'username': self.credentials['username'], 'first_name': 'Ana',
            'password1': self.credentials['password'], 'password2': self.credentials['password'],
            'rol': 'receptor', 'is_superuser': 'on',
        })
        self.assertRedirects(response, '/configuracion/')
        return Usuario.objects.get()

    def company_data(self, **changes):
        self.config.refresh_from_db()
        from core.configuration import revision
        return {**self.original_company, 'accion': 'emisor', 'revision': revision(self.config.datos), **changes}

    def test_fresh_installation_opens_wizard_even_from_direct_module_urls(self):
        for path in ['/', '/inicio/', '/acceso/iniciar-sesion/', '/clientes/', '/facturas/']:
            with self.subTest(path=path):
                self.assertRedirects(self.client.get(path), '/acceso/configurar/', fetch_redirect_response=False)
        self.assertRedirects(self.client.post('/acceso/iniciar-sesion/', self.credentials),
                             '/acceso/configurar/', fetch_redirect_response=False)
        response = self.client.get('/acceso/configurar/')
        self.assertTemplateUsed(response, 'usuarios/configuracion_inicio.html')
        self.assertContains(response, 'Configuración de inicio')
        self.assertContains(response, 'Paso 1 de 2')
        self.assertContains(response, 'autocomplete="new-password"', count=2)
        self.assertNotContains(response, 'class="sidebar"')

    def test_account_creation_authenticates_and_cannot_be_repeated(self):
        user = self.create_admin()
        self.assertEqual(user.rol, 'admin')
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password(self.credentials['password']))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        for client in [self.client, Client()]:
            self.assertEqual(client.post('/acceso/configurar/', {
                'username': 'segunda', 'password1': self.credentials['password'],
                'password2': self.credentials['password'],
            }).status_code, 302)
        self.assertEqual(Usuario.objects.count(), 1)
        self.assertContains(self.client.get('/configuracion/'), 'Paso 2 de 2')

    def test_invalid_account_and_missing_csrf_do_not_create_users(self):
        data = {'username': 'propietario', 'password1': '1234', 'password2': '1234'}
        self.assertContains(self.client.post('/acceso/configurar/', data), 'Revisa los campos')
        guarded = Client(enforce_csrf_checks=True)
        self.assertEqual(guarded.post('/acceso/configurar/', data).status_code, 403)
        self.assertFalse(Usuario.objects.exists())

    def test_setup_requires_session_and_admin_privileges(self):
        self.create_admin()
        self.client.logout()
        self.assertRedirects(self.client.get('/configuracion/'),
                             '/acceso/iniciar-sesion/?next=/configuracion/', fetch_redirect_response=False)
        reader = Usuario.objects.create_user('consulta', password='Otra-cuenta!87263', rol='receptor')
        self.client.force_login(reader)
        self.assertEqual(self.client.get('/configuracion/').status_code, 403)

    def test_incomplete_setup_blocks_modules_and_resumes_after_login(self):
        self.create_admin()
        for path in ['/inicio/', '/clientes/', '/acceso/usuarios/', '/facturas/']:
            self.assertRedirects(self.client.get(path), '/configuracion/', fetch_redirect_response=False)
        self.assertRedirects(self.client.post('/acceso/usuarios/nuevo/', {}), '/configuracion/',
                             fetch_redirect_response=False)
        self.client.post('/acceso/cerrar-sesion/')
        self.assertContains(self.client.get('/acceso/iniciar-sesion/'), 'Iniciar sesión')
        response = self.client.post('/acceso/iniciar-sesion/', {**self.credentials, 'next': '/clientes/'})
        self.assertRedirects(response, '/configuracion/')
        self.assertEqual(Usuario.objects.count(), 1)

    def test_invalid_or_stale_company_form_preserves_setup_and_existing_data(self):
        self.create_admin()
        invalid = self.company_data(rnc_raw='123', email='incorrecto')
        before = dict(self.config.datos)
        response = self.client.post('/configuracion/', invalid)
        self.assertContains(response, 'Revisa los campos')
        self.assertContains(response, 'aria-invalid="true"')
        self.config.refresh_from_db()
        self.assertEqual(self.config.datos, before)
        stale = self.company_data()
        self.config.datos = {'razon_social': 'Dato de otra pestaña'}
        self.config.save()
        self.assertContains(self.client.post('/configuracion/', stale), 'Recarga la pantalla')
        self.assertTrue(company_setup_required())

    def test_finish_prepares_company_and_opens_application_without_repeating_wizard(self):
        user = self.create_admin()
        response = self.client.post('/configuracion/', self.company_data(razon_social='Empresa inicial'))
        self.assertRedirects(response, '/inicio/')
        self.assertFalse(company_setup_required())
        self.assertTrue((self.directory / 'firma/certificado.pem').is_file())
        self.assertTrue(list((self.directory / 'confianza').glob('*.pem')))
        self.assertTrue(all(s.activa for s in SecuenciaLocal.objects.all()))
        self.assertContains(self.client.get('/configuracion/'), 'Guardar emisor')
        self.assertNotContains(self.client.get('/configuracion/'), 'Paso 2 de 2')
        self.client.logout()
        response = self.client.get('/acceso/iniciar-sesion/')
        self.assertNotContains(response, 'Configurar primer administrador')
        self.assertNotContains(response, 'Configuración de inicio')
        self.assertRedirects(self.client.post('/acceso/iniciar-sesion/', self.credentials), '/inicio/')
        self.assertEqual(Usuario.objects.get().pk, user.pk)

    def test_preparation_failure_keeps_saved_fields_and_retries_without_new_account(self):
        self.create_admin()
        with patch('frontend_data.installation.prepare_company', side_effect=OSError('Fallo de prueba')), \
                self.assertLogs('core.configuration', level='ERROR'):
            response = self.client.post('/configuracion/', self.company_data(razon_social='Empresa conservada'))
        self.assertRedirects(response, '/configuracion/')
        self.assertContains(self.client.get('/configuracion/'), 'Empresa conservada')
        self.assertTrue(company_setup_required())
        self.client.logout()
        self.assertRedirects(self.client.post('/acceso/iniciar-sesion/', self.credentials), '/configuracion/')
        self.config.refresh_from_db()
        self.assertRedirects(self.client.post('/configuracion/', self.company_data(**self.config.datos)), '/inicio/')
        self.assertEqual(Usuario.objects.count(), 1)
        self.assertFalse(company_setup_required())

    def test_existing_accounts_and_company_keep_the_normal_login(self):
        Usuario.objects.create_user(**self.credentials, rol='admin')
        self.config.datos = self.original_company
        self.config.save()
        self.assertContains(self.client.get('/acceso/iniciar-sesion/'), 'Iniciar sesión')
        self.assertRedirects(self.client.get('/acceso/configurar/'), '/acceso/iniciar-sesion/')
        self.assertRedirects(self.client.post('/acceso/iniciar-sesion/', self.credentials), '/inicio/')

    def test_first_account_always_continues_with_company_even_when_fields_are_prefilled(self):
        self.config.datos = self.original_company
        self.config.save()
        self.create_admin()
        self.assertContains(self.client.get('/configuracion/'), 'Paso 2 de 2')
        self.assertTrue(company_setup_required())
        self.assertRedirects(self.client.get('/inicio/'), '/configuracion/', fetch_redirect_response=False)
        self.assertRedirects(self.client.post('/configuracion/', self.company_data()), '/inicio/')
        self.assertFalse(company_setup_required())
