from usuarios.testing import AuthenticatedTestCase
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from frontend_data import get_repository
from frontend_data.entities import LineaFactura
from frontend_data.repository import FrontendRepository
from .totales import huella_borrador
from .views_xml import construir_xml_factura


@override_settings(
    DEBUG=True,
    SESSION_ENGINE='django.contrib.sessions.backends.db',
)
@override_settings(FRONTEND_DATA_BACKEND="memory")
class DocumentoXmlTests(AuthenticatedTestCase):
    def test_xml_roundtrips_special_characters_without_injected_elements(self):
        from dataclasses import replace
        from xml.etree.ElementTree import fromstring
        from .revision import generar_xml_ecf
        from .items import resumen_lineas
        value = 'Compañía & Hijos <especial> "SRL"'
        cliente = replace(self.repo.get_cliente(1), nombre=value, direccion=value)
        linea = LineaFactura(uuid4(), 'servicio', value, value, 'Servicio',
                             Decimal('1'), Decimal('100'), Decimal('0'))
        factura = replace(self.factura, lineas=(linea,), monto_total=linea.total)
        borrador = replace(self.repo.create_borrador('31', cliente.id), lineas=(linea,))
        for xml in (construir_xml_factura(factura, cliente),
                    generar_xml_ecf(borrador, cliente, resumen_lineas((linea,)))):
            root = fromstring(xml)
            ns = {}
            self.assertEqual(root.find('.//RazonSocialComprador', ns).text, value)
            self.assertEqual(root.find('.//NombreItem', ns).text, value)
            self.assertEqual(root.find('.//DescripcionItem', ns).text, value)
            self.assertNotIn('<especial>', xml)

    def test_download_serves_the_same_parseable_xml_as_preview(self):
        from xml.etree.ElementTree import fromstring
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        response = self.client.get(reverse('comprobantes:descargar_xml', kwargs={'pk': self.factura.id}))
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertTrue(response['Content-Type'].startswith('application/xml'))
        self.assertEqual(response.content.decode(), construir_xml_factura(
            self.factura, self.repo.get_cliente(self.factura.cliente_id)))
        fromstring(response.content)

    def setUp(self):
        source = get_repository()
        self.repo = FrontendRepository(source.list_clientes(), source.list_facturas())
        patcher = patch('comprobantes.views_xml.get_repository', return_value=self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)

        # Factura existente de los fixtures (ej: id=1)
        self.factura = self.repo.get_factura(1)
        self.url = reverse('comprobantes:xml', kwargs={'pk': self.factura.id})

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(
            response,
            f"{reverse('usuarios:login')}?next={self.url}",
            fetch_redirect_response=False,
        )

    def test_404_for_non_existent_invoice(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        url_inexistente = reverse('comprobantes:xml', kwargs={'pk': 99999})
        response = self.client.get(url_inexistente)
        self.assertEqual(response.status_code, 404)

    def test_render_xml_view_success(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

        # Metadatos del encabezado y cards
        self.assertContains(response, self.factura.e_ncf)
        self.assertContains(response, 'DGII e-CF v1.0')
        self.assertContains(response, 'Validación en entidad local')
        self.assertContains(response, 'Sin firma digital')
        self.assertContains(response, 'FIRMA DIGITAL')

        # Estructura del visor de código
        self.assertContains(response, f'e-CF_{self.factura.e_ncf}.xml')
        self.assertContains(response, '&lt;ECF&gt;')
        self.assertContains(response, '&lt;Encabezado&gt;')
        self.assertNotContains(response, '&lt;Signature')

        # Botones de acción
        self.assertContains(response, 'Volver a la factura')
        self.assertContains(response, 'Copiar XML completo')
        self.assertContains(response, 'Descargar XML (.xml)')
        self.assertContains(response, 'id="btn-descargar-xml-file"')

    def test_construir_xml_factura_content_and_structure(self):
        cliente = self.repo.get_cliente(self.factura.cliente_id)
        xml = construir_xml_factura(self.factura, cliente)

        self.assertTrue(xml.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
        self.assertIn('<ECF>', xml)
        self.assertIn(f'<eNCF>{self.factura.e_ncf}</eNCF>', xml)
        self.assertIn(f'<RNCEmisor>130987653</RNCEmisor>', xml)
        self.assertIn(f'<RNCComprador>{cliente.identificacion}</RNCComprador>', xml)
        self.assertNotIn('<Signature', xml)
        self.assertIn('DEMOSTRACION LOCAL', xml)
        self.assertNotIn('<SignatureValue>', xml)
        self.assertIn('</ECF>', xml)

    @override_settings(LOCAL_ENTITY_MANAGED=True)
    def test_exempt_and_mixed_items_emit_indicador_4_and_monto_exento_for_xsd(self):
        from dataclasses import replace
        from xml.etree.ElementTree import fromstring
        from dgii_mock.validation import analizar, comprobar_xsd, validar
        cliente = self.repo.get_cliente(1)
        taxed = LineaFactura(uuid4(), 'servicio', 'Servicio gravado', '', 'Servicio', Decimal('1'), Decimal('1000'), Decimal('0'))
        exempt = LineaFactura(uuid4(), 'bien', 'Libro educativo', '', 'Unidad', Decimal('2'), Decimal('250'), Decimal('50'), exento_itbis=True)
        factura = replace(self.factura, tipo_ecf='31', e_ncf='E310000000901', lineas=(taxed, exempt), monto_total=taxed.total + exempt.total)
        xml = construir_xml_factura(factura, cliente)
        root_et = fromstring(xml)
        self.assertEqual([el.text for el in root_et.findall('.//Item/IndicadorFacturacion')], ['1', '4'])
        self.assertEqual(root_et.findtext('Encabezado/Totales/MontoGravadoTotal'), '1000.00')
        self.assertEqual(root_et.findtext('Encabezado/Totales/MontoExento'), '450.00')
        self.assertEqual(root_et.findtext('Encabezado/Totales/TotalITBIS'), '180.00')
        self.assertEqual(root_et.findtext('Encabezado/Totales/MontoTotal'), '1630.00')

        root = analizar(xml.encode())
        ok, detalle = comprobar_xsd(root, '31', contenido=True)
        self.assertTrue(ok, detalle)
        checks = validar(root)
        self.assertEqual([c['codigo'] for c in checks if c['estado'] == 'error'], ['FIRMA'])

        # También todo exento (ITBIS 0.00)
        only_exempt = replace(self.factura, tipo_ecf='32', e_ncf='E320000000902', lineas=(exempt,), monto_total=exempt.total)
        xml_exempt = construir_xml_factura(only_exempt, self.repo.get_cliente(2))
        root_exempt = analizar(xml_exempt.encode())
        ok_exempt, detalle_exempt = comprobar_xsd(root_exempt, '32', contenido=True)
        self.assertTrue(ok_exempt, detalle_exempt)
        self.assertEqual([c['codigo'] for c in validar(root_exempt) if c['estado'] == 'error'], ['FIRMA'])

    def test_emitted_invoice_custom_items_rendered_in_xml(self):
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})
        cliente = self.repo.get_cliente(1)
        linea = LineaFactura(
            id=uuid4(),
            tipo='servicio',
            concepto='Licencia Enterprise e-CF Transaccional',
            descripcion='Licenciamiento anual de software fiscal',
            unidad='Servicio',
            cantidad=Decimal('1.00'),
            precio=Decimal('80000.00'),
            descuento=Decimal('0.00'),
        )
        borrador = self.repo.create_borrador(tipo_ecf='31', cliente_id=cliente.id)
        self.repo.update_borrador(
            borrador.id,
            fecha_emision=date(2026, 10, 22),
            tipo_ingreso='01',
            tipo_pago='contado',
            forma_pago='02',
            lineas=(linea,),
            revision_lineas=1,
        )
        huella = huella_borrador(self.repo.get_borrador(borrador.id))
        self.repo.guardar_totales(borrador.id, huella=huella, recalcular=True)
        factura_emitida = self.repo.emitir_factura(borrador.id, huella=huella)

        xml = construir_xml_factura(factura_emitida, cliente)
        self.assertIn('Licencia Enterprise e-CF Transaccional', xml)
        self.assertIn('<MontoTotal>94400.00</MontoTotal>', xml)

        # En la vista web también debe renderizar
        url_emitida = reverse('comprobantes:xml', kwargs={'pk': factura_emitida.id})
        response = self.client.get(url_emitida)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Licencia Enterprise e-CF Transaccional')
