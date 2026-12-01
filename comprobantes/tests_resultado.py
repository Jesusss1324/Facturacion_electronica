from usuarios.testing import AuthenticatedTestCase
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from frontend_data import get_repository
from frontend_data.repository import FrontendRepository


@override_settings(
    DEBUG=True,
    SESSION_ENGINE='django.contrib.sessions.backends.db',
)
@override_settings(FRONTEND_DATA_BACKEND="memory")
class ResultadoEmisionTests(AuthenticatedTestCase):
    def setUp(self):
        source = get_repository()
        self.repo = FrontendRepository(source.list_clientes(), source.list_facturas())
        patcher = patch('comprobantes.views_resultado.get_repository', return_value=self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)

        # Factura existente de los fixtures (ej: id=1)
        self.factura = self.repo.get_factura(1)
        self.url = reverse('comprobantes:resultado', kwargs={'pk': self.factura.id})

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(
            response,
            f"{reverse('usuarios:login')}?next={self.url}",
            fetch_redirect_response=False,
        )

    def test_404_for_non_existent_invoice(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        url_inexistente = reverse('comprobantes:resultado', kwargs={'pk': 99999})
        response = self.client.get(url_inexistente)
        self.assertEqual(response.status_code, 404)

    def test_historical_result_uses_saved_state_without_invented_verdict(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        response = self.client.get(self.url)
        self.assertContains(response, 'Resultado histórico de demostración')
        self.assertContains(response, self.factura.e_ncf)
        self.assertContains(response, 'Sin operación de emisión registrada')
        for invented in ('MCK-', 'RN-008', 'RN-032', 'RespuestaRecepcion', 'XML-DSig RSA-SHA256 OK', 'Comprobante Aceptado por DGII', 'id="btn-copiar-xml-nodo"'):
            self.assertNotContains(response, invented)

    def test_simulation_parameters_do_not_change_saved_historical_result(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        before = self.repo.get_factura(self.factura.id)
        response = self.client.get(self.url + '?simular_estado=rechazado&estado=anulado')
        self.assertEqual(response.context['factura'], before)
        self.assertContains(response, 'Aprobado (histórico sin operación)')
        self.assertNotContains(response, 'RN-032')
        self.assertEqual(self.repo.get_factura(self.factura.id), before)

    def test_missing_reception_and_original_items_are_explicit(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        from dataclasses import replace
        self.repo._facturas[self.factura.id] = replace(self.factura, track_id='')
        response = self.client.get(self.url)
        self.assertContains(response, 'Sin seguimiento registrado')
        self.assertContains(response, 'No hay conceptos originales guardados')
        self.assertContains(response, 'No hay dictamen')
        self.assertNotContains(response, 'TRK-2026-')
        self.assertNotContains(response, 'DGII-REC-')
        for name in ('detalle', 'pdf', 'xml'):
            self.assertContains(response, reverse('comprobantes:' + name, kwargs={'pk': self.factura.id}))
