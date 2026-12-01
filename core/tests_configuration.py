from datetime import date, timedelta
from unittest.mock import patch
from django.test import TestCase, override_settings
from usuarios.models import Usuario
from frontend_data.models import ConfiguracionEmisor, SecuenciaLocal, EventoRegistro
from .configuration import revision, datos_secuencia
from comprobantes.signature_testing import CertificadosPruebaMixin


@override_settings(LOCAL_ENTITY_ENABLED=False)
class ConfiguracionTests(CertificadosPruebaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.user=Usuario.objects.create_user('admin-config',password='Configuracion!9283',rol='admin')
        self.client.force_login(self.user)
        self.config=ConfiguracionEmisor.objects.get(pk='principal')

    def test_emitter_edit_persists_and_is_audited(self):
        data={**self.config.datos,'revision':revision(self.config.datos),'accion':'emisor',
              'razon_social':'Empresa administrada & persistente','email':'nuevo@example.com'}
        self.assertEqual(self.client.post('/configuracion/',data).status_code,302)
        self.config.refresh_from_db()
        self.assertEqual(self.config.datos['razon_social'],data['razon_social'])
        self.assertTrue(EventoRegistro.objects.filter(titulo='Configuración del emisor actualizada').exists())
        self.assertContains(self.client.get('/configuracion/'),'Empresa administrada &amp; persistente')
        self.assertContains(self.client.post('/configuracion/',data),'cambió')

    def test_invalid_identification_and_email_do_not_save(self):
        data={**self.config.datos,'revision':revision(self.config.datos),'accion':'emisor',
              'rnc_raw':'123','email':'incorrecto'}
        self.assertEqual(self.client.post('/configuracion/',data).status_code,200)
        before=self.config.datos
        self.config.refresh_from_db()
        self.assertEqual(before,self.config.datos)

    def sequence_data(self,seq,**changes):
        data={**datos_secuencia(seq),'revision':revision(datos_secuencia(seq)),
              'vencimiento':date.today()+timedelta(days=365),**changes}
        return {'accion':seq.tipo_ecf,**{'e'+seq.tipo_ecf+'-'+k:v for k,v in data.items()}}

    def test_sequence_cannot_go_back_and_stale_form_cannot_overwrite_emission(self):
        seq=SecuenciaLocal.objects.get(pk='31')
        self.assertContains(self.client.post('/configuracion/',self.sequence_data(seq,siguiente=1)),'retroceder')
        stale=self.sequence_data(seq)
        SecuenciaLocal.objects.filter(pk='31').update(siguiente=seq.siguiente+1)
        self.assertContains(self.client.post('/configuracion/',stale),'contador cambió')

    def test_sequence_changes_activation_limit_and_expiry(self):
        seq=SecuenciaLocal.objects.get(pk='32')
        response=self.client.post('/configuracion/',self.sequence_data(seq,activa='',limite=seq.siguiente+10))
        self.assertEqual(response.status_code,302)
        seq.refresh_from_db()
        self.assertFalse(seq.activa)
        self.assertEqual(seq.limite,seq.siguiente+10)
        self.assertContains(self.client.post('/configuracion/',self.sequence_data(seq,activa='on',
            vencimiento=date.today()-timedelta(days=1))),'rango vencido')

    def test_private_keys_and_passwords_are_never_rendered(self):
        response=self.client.get('/configuracion/')
        self.assertNotContains(response,'BEGIN ENCRYPTED PRIVATE KEY')
        self.assertNotContains(response,'PRIVATE KEY-----')
        self.assertNotContains(response,(self.material_prueba/'firma'/'clave.password').read_text())

    def test_valid_identification_for_another_certificate_is_rejected(self):
        from dgii_mock.identification import digito
        data={**self.config.datos,'revision':revision(self.config.datos),'accion':'emisor',
              'rnc_raw':'13123456'+digito('13123456')}
        self.assertContains(self.client.post('/configuracion/',data),'corresponder al certificado')
        before=self.config.datos
        self.config.refresh_from_db()
        self.assertEqual(self.config.datos,before)
