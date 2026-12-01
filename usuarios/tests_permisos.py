from datetime import timedelta
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .models import Usuario, IntentoAcceso
from frontend_data.models import EventoRegistro


@override_settings(LOCAL_ENTITY_ENABLED=False)
class PermisosTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user('administrador', password='Acceso-seguro!4921', rol='admin')
        self.emisor = Usuario.objects.create_user('emisor', password='Acceso-seguro!4921', rol='emisor')
        self.consulta = Usuario.objects.create_user('consulta', password='Acceso-seguro!4921', rol='receptor')

    def test_demo_account_has_no_access_even_in_debug(self):
        with override_settings(DEBUG=True, FRONTEND_AUTH_ENABLED=True):
            self.client.post('/acceso/iniciar-sesion/', {'username':'user','password':'1234'})
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_read_only_role_cannot_mutate_or_open_workflows(self):
        self.client.force_login(self.consulta)
        for path in ('/facturas/nueva/tipo/', '/clientes/nuevo/', '/clientes/1/editar/',
                     '/clientes/1/estado/', '/facturas/1/operacion/reanudar/',
                     '/acceso/usuarios/', '/configuracion/', '/bitacora/'):
            for method in ('get','post'):
                with self.subTest(path=path,method=method):
                    self.assertEqual(getattr(self.client,method)(path).status_code,403)
        self.assertEqual(self.client.get('/facturas/').status_code,200)
        self.assertEqual(self.client.get('/clientes/').status_code,200)
        self.assertNotContains(self.client.get('/inicio/'), '/acceso/usuarios/')

    def test_emitter_can_operate_but_cannot_administer(self):
        self.client.force_login(self.emisor)
        self.assertEqual(self.client.get('/facturas/nueva/tipo/').status_code,200)
        self.assertEqual(self.client.get('/clientes/nuevo/').status_code,200)
        for path in ('/configuracion/','/acceso/usuarios/','/bitacora/'):
            self.assertEqual(self.client.get(path).status_code,403)

    def edit_data(self, user, **changes):
        return {'rol':user.rol,'is_active':'on','version':user.session_version, **changes}

    def test_changes_revoke_sessions_and_cannot_be_overwritten_by_stale_form(self):
        other = Client()
        other.force_login(self.emisor)
        self.client.force_login(self.admin)
        path=f'/acceso/usuarios/{self.emisor.pk}/editar/'
        self.assertEqual(self.client.post(path,self.edit_data(self.emisor,rol='receptor')).status_code,302)
        self.assertEqual(other.get('/inicio/').status_code,302)
        self.assertContains(self.client.post(path,self.edit_data(self.emisor)), 'otra sesión')
        self.emisor.refresh_from_db()
        self.assertEqual(self.emisor.rol,'receptor')

    def test_cannot_disable_or_demote_self(self):
        self.client.force_login(self.admin)
        for changes in ({'rol':'emisor'},{'is_active':''}):
            self.assertContains(self.client.post(f'/acceso/usuarios/{self.admin.pk}/editar/',
                self.edit_data(self.admin,**changes)), 'No puedes desactivar')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.admin.rol,'admin')

    def test_password_reset_is_hashed_and_not_logged(self):
        self.client.force_login(self.admin)
        password='Otra-clave-segura!5739'
        self.assertEqual(self.client.post(f'/acceso/usuarios/{self.emisor.pk}/editar/',
            self.edit_data(self.emisor,nueva_password=password,confirmar_password=password)).status_code,302)
        self.emisor.refresh_from_db()
        self.assertTrue(self.emisor.check_password(password))
        self.assertNotEqual(self.emisor.password,password)
        self.assertNotIn(password,str(list(EventoRegistro.objects.filter(modulo='sistema').values())))

    def test_weak_password_and_privilege_injection_rejected(self):
        self.client.force_login(self.admin)
        data={'username':'nuevo','rol':'receptor','password1':'1234','password2':'1234','is_superuser':'on'}
        self.assertEqual(self.client.post('/acceso/usuarios/nuevo/',data).status_code,200)
        self.assertFalse(Usuario.objects.filter(username='nuevo').exists())
        data.update(password1='Acceso-nuevo!92837',password2='Acceso-nuevo!92837')
        self.assertEqual(self.client.post('/acceso/usuarios/nuevo/',data).status_code,302)
        self.assertFalse(Usuario.objects.get(username='nuevo').is_superuser)

    def test_throttle_persists_and_expires(self):
        data={'username':'emisor','password':'equivocada'}
        for _ in range(5):
            self.assertEqual(self.client.post('/acceso/iniciar-sesion/',data).status_code,200)
        data['password']='Acceso-seguro!4921'
        self.assertEqual(Client().post('/acceso/iniciar-sesion/',data).status_code,429)
        IntentoAcceso.objects.update(inicio=timezone.now()-timedelta(minutes=11))
        self.assertEqual(self.client.post('/acceso/iniciar-sesion/',data).status_code,302)

    def test_logout_revokes_copied_cookie(self):
        from django.conf import settings
        self.client.force_login(self.admin)
        stolen=Client()
        stolen.cookies[settings.SESSION_COOKIE_NAME]=self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.client.post('/acceso/cerrar-sesion/')
        self.assertEqual(stolen.get('/inicio/').status_code,302)

    def test_csrf_required_for_administration(self):
        guarded=Client(enforce_csrf_checks=True)
        guarded.force_login(self.admin)
        self.assertEqual(guarded.post('/acceso/usuarios/nuevo/',{}).status_code,403)
        self.assertEqual(guarded.post('/configuracion/',{}).status_code,403)

    def test_existing_users_close_bootstrap(self):
        self.assertEqual(self.client.post('/acceso/configurar/',{'username':'intruso'}).status_code,302)
        self.assertEqual(Usuario.objects.count(),3)

    def test_app_admin_cannot_take_over_a_django_superuser(self):
        root=Usuario.objects.create_superuser('superusuario',password='Clave-superusuario!7293')
        self.client.force_login(self.admin)
        path=f'/acceso/usuarios/{root.pk}/editar/'
        self.assertEqual(self.client.get(path).status_code,403)
        self.assertEqual(self.client.post(path,self.edit_data(root,nueva_password='Intento-escalada!1983',
            confirmar_password='Intento-escalada!1983')).status_code,403)
        root.refresh_from_db()
        self.assertTrue(root.check_password('Clave-superusuario!7293'))


class PrimerAdministradorTests(TestCase):
    def test_first_admin_has_real_password_and_bootstrap_closes(self):
        response=self.client.post('/acceso/configurar/',{'username':'propietario','rol':'receptor',
            'password1':'Primera-clave!7639','password2':'Primera-clave!7639'})
        self.assertRedirects(response,'/configuracion/')
        user=Usuario.objects.get()
        self.assertEqual(user.rol,'admin')
        self.assertTrue(user.check_password('Primera-clave!7639'))
        self.client.logout()
        self.assertEqual(self.client.get('/acceso/configurar/').status_code,302)
