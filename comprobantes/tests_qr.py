from usuarios.testing import AuthenticatedTestCase
from datetime import date
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from django.test import TestCase, override_settings
from django.urls import reverse
from pypdf import PdfReader

from frontend_data import get_repository
from frontend_data.emission import procesar_pendientes
from frontend_data.entities import LineaFactura
from frontend_data.models import ConfiguracionEmisor, OperacionEmision
from .pdf_testing import leer_qr_pdf
from .qr_document import datos_qr
from .signature_testing import CertificadosPruebaMixin
from .totales import huella_borrador


@override_settings(DEBUG=True, FRONTEND_DATA_BACKEND='sqlite',
                   LOCAL_ENTITY_ENABLED=False, SESSION_ENGINE='django.contrib.sessions.backends.db',
                   LOCAL_VERIFICATION_BASE_URL='http://127.0.0.1:8000')
class PdfQRTests(CertificadosPruebaMixin, AuthenticatedTestCase):
    def setUp(self):
        super().setUp()
        self.repo = get_repository()
        self.client.post('/acceso/iniciar-sesion/', {'username': 'user', 'password': '1234'})

    def emitir(self, tipo='31', cantidad_lineas=1):
        draft = self.repo.create_borrador(tipo, 1 if tipo == '31' else 2)
        self.repo.update_borrador(draft.id, fecha_emision=date.today())
        for i in range(cantidad_lineas):
            self.repo.guardar_linea(draft.id, LineaFactura(uuid4(), 'servicio', f'Concepto {i+1:03d} & soporte',
                'Descripción íntegra <verificada> ' + 'Detalle del servicio. ' * (8 if cantidad_lineas > 1 else 1),
                'Servicio', Decimal('2.50'), Decimal('123.45'), Decimal('1.01')), i)
        h = huella_borrador(self.repo.get_borrador(draft.id))
        self.repo.guardar_totales(draft.id, h, recalcular=True)
        factura = self.repo.emitir_factura(draft.id, h)
        self.assertEqual(procesar_pendientes(operacion_id=self.repo.get_operacion_factura(factura.id).id), 1)
        return factura, OperacionEmision.objects.get(factura_id=factura.id)

    def pdf(self, factura):
        response = self.client.get(reverse('comprobantes:descargar_pdf', args=[factura.id]))
        self.assertEqual(response.status_code, 200)
        return response.content

    def test_e31_e32_pdf_qr_decodes_to_same_local_reference_as_views(self):
        for tipo in ('31', '32'):
            with self.subTest(tipo=tipo):
                factura, op = self.emitir(tipo)
                qr = datos_qr(op)
                raw = self.pdf(factura)
                self.assertEqual(leer_qr_pdf(raw), [qr['url']])
                for vista in ('detalle', 'pdf'):
                    response = self.client.get(reverse('comprobantes:' + vista, args=[factura.id]))
                    self.assertContains(response, qr['url'])
                    self.assertContains(response, qr['imagen_url'])
                    self.assertNotContains(response, 'QR ILUSTRATIVO')
                svg = self.client.get(qr['imagen_url'])
                self.assertEqual(svg.status_code, 200)
                self.assertEqual(svg['Content-Type'], 'image/svg+xml')
                self.assertNotIn(b'<!DOCTYPE', svg.content)
                reader = PdfReader(BytesIO(raw))
                links = [a.get_object().get('/A', {}).get('/URI') for p in reader.pages for a in p.get('/Annots', [])]
                self.assertIn(qr['url'], links)

    def test_hundred_lines_paginate_repeat_headers_and_preserve_last_qr_and_totals(self):
        factura, op = self.emitir(cantidad_lineas=100)
        raw = self.pdf(factura)
        reader = PdfReader(BytesIO(raw))
        self.assertGreater(len(reader.pages), 2)
        text = '\n'.join(page.extract_text() for page in reader.pages)
        for i in range(1, 101):
            self.assertIn(f'Concepto {i:03d} & soporte', text)
        self.assertIn('Descripción íntegra <verificada>', text)
        for i, page in enumerate(reader.pages, 1):
            self.assertIn(f'Página {i}', page.extract_text())
            self.assertIn(factura.e_ncf, page.extract_text())
        for page in reader.pages[:-1]:
            self.assertIn('Concepto / descripción', page.extract_text())
        last = reader.pages[-1].extract_text()
        self.assertIn(f'{factura.monto_total:.2f}', last)
        self.assertIn(op.xml_sha256, last.replace('\n', ''))
        self.assertEqual(leer_qr_pdf(raw), [datos_qr(op)['url']])

    def test_public_consultation_has_minimal_data_and_does_not_write(self):
        from django.test import Client
        factura, op = self.emitir()
        qr = datos_qr(op)
        before = (op.actualizada, op.eventos.count())
        guest = Client()
        path = qr['url'].removeprefix('http://127.0.0.1:8000')
        response = guest.get(path)
        self.assertContains(response, 'Documento guardado coincide con el QR')
        self.assertContains(response, 'Sin validez fiscal')
        self.assertContains(response, op.e_ncf)
        self.assertContains(response, op.xml_sha256)
        cliente = self.repo.get_cliente(factura.cliente_id)
        for private in (cliente.nombre, cliente.identificacion, cliente.email):
            if private:
                self.assertNotContains(response, private)
        self.assertEqual(response['Cache-Control'], 'no-store')
        op.refresh_from_db()
        self.assertEqual((op.actualizada, op.eventos.count()), before)
        self.assertEqual(guest.get(qr['imagen_url']).status_code, 302)
        self.assertEqual(guest.get(reverse('comprobantes:descargar_xml', args=[factura.id])).status_code, 302)

    def test_wrong_hash_unknown_operation_and_corrupt_xml_are_not_confirmed(self):
        _, op = self.emitir()
        self.assertEqual(self.client.get(reverse('comprobantes:verificar', args=[op.id, '0'*64])).status_code, 404)
        self.assertEqual(self.client.get(reverse('comprobantes:verificar', args=[uuid4(), op.xml_sha256])).status_code, 404)
        path = reverse('comprobantes:verificar', args=[op.id, op.xml_sha256])
        OperacionEmision.objects.filter(pk=op.id).update(xml=op.xml + 'alterado')
        response = self.client.get(path)
        self.assertEqual(response.status_code, 409)
        self.assertNotContains(response, 'Documento guardado coincide', status_code=409)
        op.refresh_from_db()
        self.assertIsNone(datos_qr(op))

    def test_local_url_and_reference_survive_identity_edits_and_ignore_host_header(self):
        factura, op = self.emitir()
        original = datos_qr(op)['url']
        self.repo.update_cliente(factura.cliente_id, nombre='Cliente posterior')
        config = ConfiguracionEmisor.objects.get(pk='principal')
        config.datos = {**config.datos, 'razon_social': 'Emisor posterior'}
        config.save()
        response = self.client.get(reverse('comprobantes:pdf', args=[factura.id]), HTTP_HOST='localhost:9999')
        self.assertEqual(response.context['qr']['url'], original)
        self.assertEqual(leer_qr_pdf(self.pdf(factura)), [original])
        with override_settings(LOCAL_VERIFICATION_BASE_URL='https://example.com'):
            with self.assertRaises(ValueError):
                datos_qr(op)

    def test_history_without_xml_does_not_fabricate_qr(self):
        response = self.client.get(reverse('comprobantes:pdf', args=[1]))
        self.assertContains(response, 'QR NO DISPONIBLE')
        self.assertEqual(self.client.get(reverse('comprobantes:qr', args=[1])).status_code, 404)
