from usuarios.testing import AuthenticatedTestCase
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from frontend_data import get_repository
from frontend_data.entities import LineaFactura
from frontend_data.repository import FrontendRepository
from .totales import huella_borrador
from .signature_testing import CertificadosPruebaMixin


@override_settings(
    DEBUG=True,
    SESSION_ENGINE='django.contrib.sessions.backends.db',
)
@override_settings(FRONTEND_DATA_BACKEND="memory")
class DetalleFacturaTests(AuthenticatedTestCase):
    def setUp(self):
        source = get_repository()
        self.repo = FrontendRepository(source.list_clientes(), source.list_facturas())
        patcher = patch('comprobantes.views_detalle.get_repository', return_value=self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)

        # Factura existente de los fixtures (ej: id=1)
        self.factura = self.repo.get_factura(1)
        self.url = reverse('comprobantes:detalle', kwargs={'pk': self.factura.id})

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(
            response,
            f"{reverse('usuarios:login')}?next={self.url}",
            fetch_redirect_response=False,
        )

    def test_404_for_non_existent_invoice(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        url_inexistente = reverse('comprobantes:detalle', kwargs={'pk': 99999})
        response = self.client.get(url_inexistente)
        self.assertEqual(response.status_code, 404)

    def test_render_aprobado_default(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

        # Emisor y Encabezado
        self.assertContains(response, 'SOLUCIONES TECNOLÓGICAS DEL CARIBE, SRL')
        self.assertContains(response, 'EMISOR DE DEMOSTRACIÓN')
        self.assertContains(response, '1-30-98765-3')
        self.assertContains(response, 'FACTURA ELECTRÓNICA · ENTORNO LOCAL')
        self.assertContains(response, '● APROBADO (DEMOSTRACIÓN)')
        self.assertContains(response, self.factura.e_ncf)
        self.assertContains(response, f'data-encf="{self.factura.e_ncf}"')

        # Receptor
        cliente = self.repo.get_cliente(self.factura.cliente_id)
        self.assertContains(response, cliente.nombre)
        self.assertContains(response, cliente.identificacion_display)
        self.assertContains(response, 'CONDICIÓN DE PAGO:')

        # Tabla y totales
        self.assertContains(response, 'DESCRIPCIÓN DEL BIEN O SERVICIO')
        self.assertContains(response, 'TOTAL NETO')
        self.assertContains(response, 'CANTIDAD EN LETRAS')
        self.assertContains(response, 'QR NO DISPONIBLE')
        self.assertContains(response, 'LIQUIDACIÓN TRIBUTARIA DEL COMPROBANTE')
        self.assertContains(response, 'TOTAL FACTURA')

        # Acciones superiores
        self.assertContains(response, 'Volver al historial')
        self.assertContains(response, 'DEMOSTRACIÓN LOCAL · SIN VALIDEZ FISCAL')
        self.assertContains(response, 'Imprimir Factura')
        self.assertContains(response, 'Ver XML')
        self.assertContains(response, 'Descargar PDF')

        # No debe mostrar alertas de rechazo ni anulación
        self.assertNotContains(response, 'RECHAZO FISCAL DGII')
        self.assertNotContains(response, 'COMPROBANTE FISCAL ANULADO')

    def test_render_rechazado_simulado(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        self.repo._facturas[self.factura.id] = replace(self.factura, estado='rechazado')
        url_rechazado = self.url
        response = self.client.get(url_rechazado)
        self.assertEqual(response.status_code, 200)

        # Banner y estado de rechazo
        self.assertContains(response, 'RECHAZADO (DEMOSTRACIÓN)')
        self.assertContains(response, 'RECHAZO DE DEMOSTRACIÓN')
        self.assertContains(response, 'No hay causas de rechazo registradas')
        self.assertNotContains(response, 'RN-008')
        self.assertNotContains(response, 'RN-032')
        self.assertContains(response, 'Ver XML Rechazado')
        self.assertNotContains(response, 'COMPROBANTE FISCAL ANULADO')

    def test_render_anulado_simulado(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        self.repo._facturas[self.factura.id] = replace(self.factura, estado='anulado')
        url_anulado = self.url
        response = self.client.get(url_anulado)
        self.assertEqual(response.status_code, 200)

        # Banner y estado de anulación
        self.assertContains(response, '● ANULADO')
        self.assertContains(response, 'COMPROBANTE ANULADO (DEMOSTRACIÓN)')
        self.assertContains(response, 'No hay datos de anulación registrados.')
        self.assertNotContains(response, 'Acta de Anulación #')
        self.assertNotContains(response, 'RECHAZO FISCAL DGII')

    def test_emitted_invoice_from_draft_renders_custom_lines(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        cliente = self.repo.get_cliente(1)
        linea1 = LineaFactura(
            id=uuid4(),
            tipo='servicio',
            concepto='Consultoría Especializada en Seguridad DGII',
            descripcion='Auditoría de certificados y cifrado RSA',
            unidad='Servicio',
            cantidad=Decimal('2.00'),
            precio=Decimal('10000.00'),
            descuento=Decimal('500.00'),
        )
        borrador = self.repo.create_borrador(tipo_ecf='31', cliente_id=cliente.id)
        self.repo.update_borrador(
            borrador.id,
            fecha_emision=date(2026, 10, 20),
            tipo_ingreso='01',
            tipo_pago='contado',
            forma_pago='02',
            lineas=(linea1,),
            revision_lineas=1,
        )
        huella = huella_borrador(self.repo.get_borrador(borrador.id))
        self.repo.guardar_totales(borrador.id, huella=huella, recalcular=True)
        factura_emitida = self.repo.emitir_factura(borrador.id, huella=huella)

        url_emitida = reverse('comprobantes:detalle', kwargs={'pk': factura_emitida.id})
        response = self.client.get(url_emitida)
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, 'Consultoría Especializada en Seguridad DGII')
        self.assertContains(response, 'Auditoría de certificados y cifrado RSA')
        self.assertContains(response, factura_emitida.e_ncf)


@override_settings(
    LOCAL_ENTITY_ENABLED=False, FRONTEND_DATA_BACKEND='sqlite', DEBUG=True,
    SESSION_ENGINE='django.contrib.sessions.backends.db',
)
class DetallePersistenteTests(CertificadosPruebaMixin, AuthenticatedTestCase):
    def setUp(self):
        super().setUp()
        from frontend_data.models import OperacionEmision
        from frontend_data.emission import procesar_pendientes
        self.repo = get_repository()
        borrador = self.repo.create_borrador('31', 1)
        self.repo.update_borrador(borrador.id, fecha_emision=date.today())
        self.repo.guardar_linea(borrador.id, LineaFactura(
            uuid4(), 'servicio', 'Servicio histórico', '', 'Servicio',
            Decimal('1'), Decimal('0.25'), Decimal('0')), 0)
        huella = huella_borrador(self.repo.get_borrador(borrador.id))
        self.repo.guardar_totales(borrador.id, huella, recalcular=True)
        self.factura = self.repo.emitir_factura(borrador.id, huella)
        procesar_pendientes()
        self.op = OperacionEmision.objects.get(factura_id=self.factura.id)
        self.url = reverse('comprobantes:detalle', kwargs={'pk': self.factura.id})
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})

    def test_historical_identity_is_shared_by_detail_pdf_xml_and_processing(self):
        from frontend_data.models import ConfiguracionEmisor
        cliente = self.repo.get_cliente(1)
        config = ConfiguracionEmisor.objects.get(pk='principal')
        emisor = config.datos['razon_social']
        self.repo.update_cliente(1, nombre='Cliente posterior', direccion='Otra dirección', identificacion='999888777')
        config.datos = {**config.datos, 'razon_social': 'Emisor posterior', 'rnc_raw': '999888777'}
        config.save()
        for vista in ('detalle', 'pdf', 'xml', 'procesamiento'):
            with self.subTest(vista=vista):
                response = self.client.get(reverse('comprobantes:' + vista, kwargs={'pk': self.factura.id}))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['cliente'], cliente)
                self.assertNotContains(response, 'Cliente posterior')
                if vista != 'procesamiento':
                    self.assertEqual(response.context['emisor']['razon_social'], emisor)
                    self.assertNotContains(response, 'Emisor posterior')

    def test_detail_and_pdf_use_emission_rounding(self):
        for vista in ('detalle', 'pdf'):
            response = self.client.get(reverse('comprobantes:' + vista, kwargs={'pk': self.factura.id}))
            self.assertEqual(response.context['itbis_total'], Decimal('0.05'))
            self.assertEqual(response.context['monto_total'], self.factura.monto_total)
            self.assertEqual(response.context['items'][0]['total_neto'], Decimal('0.30'))

    def reject(self, checks):
        from frontend_data.models import FacturaRegistro
        self.op.estado = 'rechazado'
        self.op.resultado_entidad = {'trackId': 'recepcion-local-123', 'comprobaciones': checks}
        self.op.save()
        FacturaRegistro.objects.filter(pk=self.factura.id).update(estado='rechazado', track_id='recepcion-local-123')

    def test_rejection_shows_all_recorded_errors_and_escapes_entity_text(self):
        self.reject([
            {'codigo': 'RANGO', 'estado': 'error', 'detalle': 'Rango vencido <script>alert(1)</script>'},
            {'codigo': 'TOTALES', 'estado': 'error', 'detalle': 'Importes inconsistentes'},
            {'codigo': 'FIRMA', 'estado': 'pendiente', 'detalle': 'Pendiente de firma'},
        ])
        response = self.client.get(self.url + '?simular_estado=aprobado')
        self.assertContains(response, 'RECHAZO DE LA ENTIDAD LOCAL')
        self.assertContains(response, 'RANGO')
        self.assertContains(response, 'TOTALES')
        self.assertContains(response, 'recepcion-local-123')
        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')
        self.assertEqual(len(response.context['errores_entidad']), 2)
        self.assertNotContains(response, 'APROBADO DGII')
        self.assertNotContains(response, 'RN-008')
        self.assertNotContains(response, 'RN-032')

    def test_missing_rejection_cause_and_track_are_not_invented(self):
        from frontend_data.models import FacturaRegistro
        self.reject([])
        self.op.resultado_entidad = {}
        self.op.save()
        FacturaRegistro.objects.filter(pk=self.factura.id).update(track_id='')
        response = self.client.get(self.url)
        self.assertContains(response, 'No hay causas de rechazo registradas')
        self.assertContains(response, 'Pendiente de recepción')
        self.assertNotContains(response, 'DGII-REC-')

    def test_conflict_shows_saved_error_without_claiming_rejection(self):
        self.op.estado = 'conflicto'
        self.op.ultimo_error = 'e-NCF recibido con contenido diferente'
        self.op.save()
        response = self.client.get(self.url)
        self.assertContains(response, 'Conflicto de documento')
        self.assertContains(response, self.op.ultimo_error)
        self.assertNotContains(response, 'RECHAZO DE LA ENTIDAD LOCAL')

    def test_exempt_line_persists_through_sqlite_detail_pdf_and_xml(self):
        from frontend_data.emission import procesar_pendientes
        borrador = self.repo.create_borrador('31', 1)
        self.repo.update_borrador(borrador.id, fecha_emision=date.today())
        self.repo.guardar_linea(borrador.id, LineaFactura(
            uuid4(), 'bien', 'Medicamento exento', '', 'Unidad',
            Decimal('2'), Decimal('500'), Decimal('0'), exento_itbis=True), 0)
        self.repo.guardar_linea(borrador.id, LineaFactura(
            uuid4(), 'servicio', 'Consulta gravada', '', 'Servicio',
            Decimal('1'), Decimal('1000'), Decimal('0'), exento_itbis=False), 1)
        huella = huella_borrador(self.repo.get_borrador(borrador.id))
        self.repo.guardar_totales(borrador.id, huella, recalcular=True)
        factura = self.repo.emitir_factura(borrador.id, huella)
        self.assertEqual(procesar_pendientes(), 1)

        detalle_res = self.client.get(reverse('comprobantes:detalle', kwargs={'pk': factura.id}))
        self.assertEqual(detalle_res.context['base_imponible'], Decimal('1000.00'))
        self.assertEqual(detalle_res.context['monto_exento'], Decimal('1000.00'))
        self.assertEqual(detalle_res.context['itbis_total'], Decimal('180.00'))
        self.assertEqual(detalle_res.context['monto_total'], Decimal('2180.00'))
        self.assertContains(detalle_res, 'Exento')

        pdf_res = self.client.get(reverse('comprobantes:pdf', kwargs={'pk': factura.id}))
        self.assertEqual(pdf_res.context['monto_exento'], Decimal('1000.00'))
        self.assertContains(pdf_res, 'Exento')

        pdf_bin = self.client.get(reverse('comprobantes:descargar_pdf', kwargs={'pk': factura.id}))
        self.assertEqual(pdf_bin.status_code, 200)
        self.assertTrue(pdf_bin.content.startswith(b'%PDF-'))

        xml_res = self.client.get(reverse('comprobantes:descargar_xml', kwargs={'pk': factura.id}))
        self.assertIn(b'<MontoExento>1000.00</MontoExento>', xml_res.content)
        self.assertIn(b'<IndicadorFacturacion>4</IndicadorFacturacion>', xml_res.content)
