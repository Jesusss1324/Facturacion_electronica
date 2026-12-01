from django.test import TestCase
from .forms import ConfigForm
from .identification import digito
from .models import ConfiguracionEntidad


class ConfigurarNegocioNuevoTests(TestCase):
    databases={'default','entidad'}

    def test_new_business_can_set_its_authorized_issuer(self):
        config=ConfiguracionEntidad.objects.get(pk='principal')
        config.rnc_autorizado=''
        config.automatico=False
        config.save()
        rnc='13123456'+digito('13123456')
        form=ConfigForm({'rnc_autorizado':rnc,'automatico':'on','escenario':'normal','demora_segundos':0},instance=config)
        self.assertTrue(form.is_valid(),form.errors)
        form.save()
        config.refresh_from_db()
        self.assertEqual(config.rnc_autorizado,rnc)

    def test_processing_cannot_be_activated_without_valid_issuer(self):
        for rnc in ('','123'):
            config=ConfiguracionEntidad.objects.get(pk='principal')
            form=ConfigForm({'rnc_autorizado':rnc,'automatico':'on','escenario':'normal','demora_segundos':0},instance=config)
            self.assertFalse(form.is_valid())
            self.assertIn('rnc_autorizado',form.errors)

    def test_older_scenario_clients_preserve_the_existing_issuer(self):
        config=ConfiguracionEntidad.objects.get(pk='principal')
        rnc=config.rnc_autorizado
        form=ConfigForm({'automatico':'on','escenario':'respuesta_perdida','demora_segundos':0},instance=config)
        self.assertTrue(form.is_valid(),form.errors)
        form.save()
        config.refresh_from_db()
        self.assertEqual(config.rnc_autorizado,rnc)
