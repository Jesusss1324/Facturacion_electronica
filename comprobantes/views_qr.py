from decimal import Decimal
from hashlib import sha256
import re

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils.crypto import constant_time_compare
from django.views import View

from frontend_data import get_repository
from .qr_document import datos_qr, svg_qr


class CodigoQRView(LoginRequiredMixin, View):
    http_method_names = ['get', 'head', 'options']

    def get(self, request, pk):
        operacion = get_repository().get_operacion_factura(pk)
        qr = datos_qr(operacion)
        if qr is None:
            raise Http404('No existe XML guardado para este QR.')
        response = HttpResponse(svg_qr(qr['url']), content_type='image/svg+xml')
        response['Cache-Control'] = 'no-store'
        return response


class VerificarComprobanteView(View):
    """Consulta de sólo lectura, sin receptor ni acceso público al XML."""
    http_method_names = ['get', 'head', 'options']

    def get(self, request, operacion_id, huella):
        from frontend_data.models import OperacionEmision
        if not re.fullmatch(r'[0-9a-f]{64}', huella):
            raise Http404('Referencia de comprobante no encontrada.')
        operacion = OperacionEmision.objects.filter(pk=operacion_id).first()
        if not operacion or not operacion.xml or not constant_time_compare(huella, operacion.xml_sha256):
            raise Http404('Referencia de comprobante no encontrada.')
        integro = constant_time_compare(sha256(operacion.xml.encode('utf-8')).hexdigest(), huella)
        datos = operacion.instantanea
        checks = operacion.resultado_entidad.get('comprobaciones', [])
        firma_verificada = any(c.get('codigo') == 'FIRMA' and c.get('estado') == 'correcto' for c in checks)
        response = render(request, 'comprobantes/verificar.html', {
            'integro': integro, 'encf': operacion.e_ncf,
            'emisor': datos['emisor']['razon_social'], 'rnc': datos['emisor']['rnc_raw'],
            'total': Decimal(datos['factura']['monto_total']),
            'estado': operacion.get_estado_display(), 'sha256': huella,
            'firmado': bool(operacion.firma), 'firma_verificada': integro and firma_verificada,
        }, status=200 if integro else 409)
        response['Cache-Control'] = 'no-store'
        response['Referrer-Policy'] = 'no-referrer'
        response['X-Robots-Tag'] = 'noindex, nofollow'
        return response
