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



class DetalleFacturaView(LoginRequiredMixin, View):
    """Pantalla UI-15: Detalle formal del comprobante fiscal emitido (e-CF)."""
    http_method_names = ['get', 'head', 'options']
    template_name = 'comprobantes/detalle.html'

    def get(self, request, pk, *args, **kwargs):
        repository = get_repository()
        try:
            factura = repository.get_factura(pk)
            factura, cliente, emisor, operacion = datos_comprobante(repository, factura)
        except KeyError as error:
            raise Http404('Factura o cliente no encontrado.') from error

        # El estado mostrado corresponde siempre al registro guardado.
        estado = factura.estado

        # Formato de fecha
        fecha_emision = factura.fecha_emision
        if hasattr(fecha_emision, 'astimezone'):
            fecha_display = fecha_emision.astimezone(ZoneInfo('America/Santo_Domingo')).strftime('%d/%m/%Y - %H:%M')
        elif hasattr(fecha_emision, 'strftime'):
            fecha_display = fecha_emision.strftime('%d/%m/%Y - %H:%M')
        else:
            fecha_display = str(fecha_emision)

        # Datos de anulación o rechazo
        acta_anulacion = factura.acta_anulacion
        fecha_anulacion = factura.fecha_anulacion
        causal_anulacion = factura.causal_anulacion
        comprobaciones = operacion.resultado_entidad.get('comprobaciones', []) if operacion else []
        errores_entidad = [c for c in comprobaciones if c.get('estado') == 'error']

        # Construcción de ítems y liquidación
        desglose = desglose_factura(factura)
        items = desglose['items']
        subtotal_bruto = desglose['subtotal_bruto']
        descuento_total = desglose['descuento_total']
        base_imponible = desglose['base_imponible']
        monto_exento = desglose['monto_exento']
        itbis_total = desglose['itbis_total']
        monto_total_calc = desglose['monto_total']

        # Monto formal en letras
        texto_letras = monto_en_letras(monto_total_calc).upper()
        texto_letras = texto_letras.replace('PESOS DOMINICANOS CON', 'PESOS CON').replace('PESO DOMINICANO CON', 'PESO CON')
        cantidad_en_letras = f'"{texto_letras}"'

        context = {
            'factura': factura,
            'cliente': cliente,
            'emisor': emisor,
            'operacion': operacion,
            'qr': datos_qr(operacion),
            'track_id': seguimiento(factura, operacion),
            'estado_display': operacion.get_estado_display() if operacion else estado.capitalize() + ' (demostración)',
            'estado': estado,
            'es_aprobado': estado == 'aprobado',
            'es_rechazado': estado == 'rechazado',
            'es_anulado': estado == 'anulado',
            'fecha_display': fecha_display,
            'vencimiento_secuencia': factura.vencimiento_secuencia,
            'items': items,
            'subtotal_bruto': subtotal_bruto,
            'descuento_total': descuento_total,
            'base_imponible': base_imponible,
            'itbis_total': itbis_total,
            'monto_exento': monto_exento,
            'monto_total': monto_total_calc,
            'cantidad_en_letras': cantidad_en_letras,
            'errores_entidad': errores_entidad,
            'ultimo_error': operacion.ultimo_error if operacion else '',
            'acta_anulacion': acta_anulacion,
            'fecha_anulacion': fecha_anulacion,
            'causal_anulacion': causal_anulacion,
        }
        return render(request, self.template_name, context)
