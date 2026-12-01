from usuarios.testing import AuthenticatedTestCase
import csv
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
from io import StringIO
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from frontend_data import get_repository
from frontend_data.entities import LineaFactura
from frontend_data.models import ConfiguracionEmisor, FacturaRegistro
from .totales import huella_borrador


class Links(HTMLParser):
    def __init__(self, raw):
        super().__init__()
        self.urls = []
        self.feed(raw.decode())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and attrs.get('href'):
            self.urls.append(attrs['href'])


@override_settings(DEBUG=True, FRONTEND_DATA_BACKEND='sqlite',
                   LOCAL_ENTITY_ENABLED=False, SESSION_ENGINE='django.contrib.sessions.backends.db')
class HistorialPersistenteTests(AuthenticatedTestCase):
    def setUp(self):
        self.repo = get_repository()
        self.cliente = self.repo.get_cliente(1)
        self.emisor = dict(ConfiguracionEmisor.objects.get(pk='principal').datos)
        b = self.repo.create_borrador('31', 1)
        self.repo.update_borrador(b.id, fecha_emision=date.today())
        self.repo.guardar_linea(b.id, LineaFactura(uuid4(), 'servicio', 'Concepto histórico & conservado', '',
            'Servicio', Decimal('1'), Decimal('100'), Decimal('0')), 0)
        h = huella_borrador(self.repo.get_borrador(b.id))
        self.repo.guardar_totales(b.id, h, recalcular=True)
        self.factura = self.repo.emitir_factura(b.id, h)
        self.op = self.repo.get_operacion_factura(self.factura.id)
        self.repo.update_cliente(1, nombre='Cliente posterior sin historia', identificacion='999888777')
        config = ConfiguracionEmisor.objects.get(pk='principal')
        config.datos = {**config.datos, 'razon_social': 'Emisor posterior sin historia', 'rnc_raw': '999888777'}
        config.save()
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})

    def test_both_views_and_search_keep_original_parties(self):
        for vista in ('tabla', 'dividida'):
            response = self.client.get('/facturas/', {'origen': 'local', 'q': self.cliente.nombre, 'vista': vista})
            self.assertEqual(response.context['paginator'].count, 1)
            self.assertContains(response, self.cliente.nombre)
            self.assertNotContains(response, 'Cliente posterior sin historia')
            if vista == 'dividida':
                self.assertEqual(response.context['expediente']['emisor']['razon_social'], self.emisor['razon_social'])
                self.assertNotContains(response, 'Emisor posterior sin historia')
        for query in ('Cliente posterior sin historia', '999888777'):
            response = self.client.get('/facturas/', {'origen': 'local', 'q': query})
            self.assertEqual(response.context['paginator'].count, 0)

    def test_csv_exports_snapshot_source_state_and_only_saved_tracking(self):
        response = self.client.get('/facturas/', {'origen': 'local', 'q': self.factura.e_ncf, 'export': 'csv'})
        self.assertEqual(response.content.count(b'\xef\xbb\xbf'), 1)
        rows = list(csv.DictReader(StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['Razón Social Receptor'], self.cliente.nombre)
        self.assertEqual(rows[0]['Razón Social Emisor'], self.emisor['razon_social'])
        self.assertEqual(rows[0]['RNC Emisor'], self.emisor['rnc_raw'])
        self.assertEqual(rows[0]['TrackId almacenado'], '')
        self.assertEqual(rows[0]['Fuente de datos'], 'Instantánea de emisión')
        self.assertEqual(rows[0]['Origen'], 'Emisión local')
        self.assertNotIn('DGII-REC-', response.content.decode())

    def test_local_calendar_filter_matches_table_and_csv(self):
        self.op.instantanea['factura']['fecha_emision'] = '2026-11-16T02:00:00+00:00'
        self.op.save()
        params = {'origen': 'local', 'fecha_desde': '2026-11-15', 'fecha_hasta': '2026-11-15', 'vista': 'tabla'}
        response = self.client.get('/facturas/', params)
        self.assertEqual(response.context['paginator'].count, 1)
        self.assertContains(response, '15/11/2026')
        self.assertContains(response, '22:00')
        rows = list(csv.DictReader(StringIO(self.client.get('/facturas/', {**params, 'export': 'csv'}).content.decode('utf-8-sig'))))
        self.assertEqual(rows[0]['Fecha Emisión'], '15/11/2026 22:00')

    def test_history_explicitly_marks_missing_snapshot_and_does_not_invent_items(self):
        response = self.client.get('/facturas/', {'origen': 'historico', 'selected_id': '1'})
        self.assertEqual(response.context['paginator'].count, 128)
        self.assertEqual(response.context['expediente']['items'], [])
        self.assertContains(response, 'Demostración / sin operación')
        self.assertContains(response, 'Sin conceptos originales guardados')
        self.assertNotContains(response, 'Sincronizado DGII')
        self.assertNotContains(response, 'Aprobado y Timbrado por DGII')

    def test_local_operation_states_are_not_rendered_as_annulment(self):
        for estado in ('pendiente', 'consultar', 'validado_con_firma', 'conflicto', 'rechazado'):
            self.op.estado = estado
            self.op.save()
            response = self.client.get('/facturas/', {'origen': 'local'})
            self.assertEqual(response.context['expediente']['resumen'].estado_display, self.op.get_estado_display())
            self.assertContains(response, self.op.get_estado_display())
            self.assertNotContains(response, 'Comprobante Anulado')

    def test_navigation_and_export_links_preserve_dates_origin_and_encoded_search(self):
        params = {'origen': 'historico', 'q': 'Nova & Caribe', 'fecha_desde': '2026-01-01',
                  'fecha_hasta': '2026-12-31', 'mostrar': '20'}
        response = self.client.get('/facturas/', params)
        urls = Links(response.content).urls
        exports = [parse_qs(urlsplit(u).query) for u in urls if 'export=csv' in u]
        self.assertEqual(len(exports), 1)
        for key, value in params.items():
            self.assertEqual(exports[0][key], [value])
        modes = [parse_qs(urlsplit(u).query) for u in urls if 'vista=tabla' in u]
        self.assertTrue(modes)
        self.assertEqual(modes[0]['origen'], ['historico'])
        self.assertEqual(modes[0]['fecha_desde'], ['2026-01-01'])

    def test_history_reads_operations_in_one_query_without_mutating_them(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get('/facturas/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sum('FROM "frontend_data_operacionemision"' in q['sql'] for q in queries), 1)
        self.op.refresh_from_db()
        self.assertEqual(self.op.estado, 'pendiente')
        self.assertEqual(self.op.eventos.count(), 1)
        self.assertEqual(FacturaRegistro.objects.count(), 129)

    def test_historical_pages_ignore_forged_state_in_query_parameters(self):
        stored = self.repo.get_factura(1)
        for suffix in ('', 'xml/', 'pdf/', 'resultado/'):
            response = self.client.get('/facturas/1/' + suffix + '?simular_estado=anulado&estado=rechazado')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['factura'].estado, stored.estado)
            if 'estado' in response.context:
                self.assertEqual(response.context['estado'], stored.estado)
