from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.shortcuts import render
from django.views import View

from frontend_data import get_repository
from .revision import monto_en_letras
from .presentation import datos_comprobante, desglose_factura, seguimiento
from .qr_document import datos_qr



class RepresentacionImpresaPdfView(LoginRequiredMixin, View):
    """Pantalla UI-17: Visor de representación impresa de demostración."""
    http_method_names = ['get', 'head', 'options']
    template_name = 'comprobantes/pdf.html'

    def get_context(self, request, pk):
        repository = get_repository()
        try:
            factura = repository.get_factura(pk)
            factura, cliente, emisor, operacion = datos_comprobante(repository, factura)
        except KeyError as error:
            raise Http404('Factura o cliente no encontrado.') from error

        # Estado del comprobante
        estado = factura.estado

        # Fechas
        fecha_emision = factura.fecha_emision
        if hasattr(fecha_emision, 'astimezone'):
            fecha_display = fecha_emision.astimezone(ZoneInfo('America/Santo_Domingo')).strftime('%d/%m/%Y - %H:%M')
            fecha_corta = fecha_emision.astimezone(ZoneInfo('America/Santo_Domingo')).strftime('%d/%m/%Y')
        elif hasattr(fecha_emision, 'strftime'):
            fecha_display = fecha_emision.strftime('%d/%m/%Y - %H:%M')
            fecha_corta = fecha_emision.strftime('%d/%m/%Y')
        else:
            fecha_display = str(fecha_emision)
            fecha_corta = str(fecha_emision).split(' ')[0]

        desglose = desglose_factura(factura)
        items = desglose['items']
        subtotal_bruto = desglose['subtotal_bruto']
        descuento_total = desglose['descuento_total']
        base_imponible = desglose['base_imponible']
        monto_exento = desglose['monto_exento']
        itbis_total = desglose['itbis_total']
        total = desglose['monto_total']

        # Monto formal en letras
        texto_letras = monto_en_letras(total).upper()
        texto_letras = texto_letras.replace('PESOS DOMINICANOS CON', 'PESOS CON').replace('PESO DOMINICANO CON', 'PESO CON')
        cantidad_en_letras = f'"{texto_letras}"'

        context = {
            'factura': factura,
            'cliente': cliente,
            'emisor': emisor,
            'estado': estado,
            'es_aprobado': estado == 'aprobado',
            'es_rechazado': estado == 'rechazado',
            'es_anulado': estado == 'anulado',
            'fecha_display': fecha_display,
            'fecha_corta': fecha_corta,
            'vencimiento_secuencia': factura.vencimiento_secuencia,
            'items': items,
            'subtotal_bruto': subtotal_bruto,
            'descuento_total': descuento_total,
            'base_imponible': base_imponible,
            'itbis_total': itbis_total,
            'monto_exento': monto_exento,
            'monto_total': total,
            'cantidad_en_letras': cantidad_en_letras,
            'track_id': seguimiento(factura, operacion),
            'operacion': operacion,
            'qr': datos_qr(operacion),
        }
        return context

    def get(self, request, pk, *args, **kwargs):
        return render(request, self.template_name, self.get_context(request, pk))


class DescargarPdfView(RepresentacionImpresaPdfView):
    """Descarga PDF de demostración con los mismos datos que el visor."""
    def get(self, request, pk, *args, **kwargs):
        from django.http import HttpResponse
        from .pdf_document import construir_pdf
        context = self.get_context(request, pk)
        response = HttpResponse(construir_pdf(context), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="e-CF_{context["factura"].e_ncf}.pdf"'
        return response
