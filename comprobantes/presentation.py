"""Datos históricos comunes a las pantallas de un comprobante emitido."""
from dataclasses import replace
from decimal import Decimal

from frontend_data.configuration import get_emisor_info
from frontend_data.entities import Cliente, Factura


def desglose_factura(factura):
    """Construye las líneas y los subtotales gravado/exento de una factura."""
    total = factura.monto_total
    if factura.lineas:
        items = []
        subtotal_bruto = Decimal('0.00')
        descuento_total = Decimal('0.00')
        base_imponible = Decimal('0.00')
        monto_exento = Decimal('0.00')
        itbis_total = Decimal('0.00')

        for idx, linea in enumerate(factura.lineas, start=1):
            bruto = linea.bruto
            base_gravada = linea.base_gravada
            base_exenta = linea.base_exenta
            itbis_liq = linea.itbis
            neto = linea.total

            subtotal_bruto += bruto
            descuento_total += linea.descuento
            base_imponible += base_gravada
            monto_exento += base_exenta
            itbis_total += itbis_liq

            items.append({
                'numero': f'{idx:02d}',
                'concepto': linea.concepto,
                'descripcion': linea.descripcion,
                'unidad_display': 'Glb' if linea.tipo == 'servicio' else 'Ud',
                'tipo_unidad': f'({linea.tipo_display})',
                'cantidad': linea.cantidad,
                'precio': linea.precio,
                'descuento': linea.descuento,
                'exento_itbis': linea.exento_itbis,
                'itbis_pct': linea.itbis_porcentaje_display,
                'itbis_liq': itbis_liq,
                'total_neto': neto,
            })
        return {
            'items': items,
            'subtotal_bruto': subtotal_bruto,
            'descuento_total': descuento_total,
            'base_imponible': base_imponible,
            'monto_exento': monto_exento,
            'itbis_total': itbis_total,
            'monto_total': base_imponible + monto_exento + itbis_total,
        }

    base = (total / Decimal('1.18')).quantize(Decimal('0.01'))
    itbis = total - base
    return {
        'items': [{
            'numero': '01',
            'concepto': 'Desglose ilustrativo del importe histórico',
            'descripcion': 'Sin conceptos originales guardados. No acredita bienes o servicios facturados.',
            'unidad_display': 'Glb',
            'tipo_unidad': '(Servicio)',
            'cantidad': Decimal('1.00'),
            'precio': base,
            'descuento': Decimal('0.00'),
            'exento_itbis': False,
            'itbis_pct': '18%',
            'itbis_liq': itbis,
            'total_neto': total,
        }],
        'subtotal_bruto': base,
        'descuento_total': Decimal('0.00'),
        'base_imponible': base,
        'monto_exento': Decimal('0.00'),
        'itbis_total': itbis,
        'monto_total': total,
    }


def datos_comprobante(repository, factura):
    operacion = repository.get_operacion_factura(factura.id)
    if operacion is None:
        return factura, repository.get_cliente(factura.cliente_id), get_emisor_info(), None

    return datos_instantanea(factura, operacion) + (operacion,)


def datos_instantanea(factura, operacion):
    from frontend_data.emission import _snapshot_entity
    datos = operacion.instantanea
    historica = _snapshot_entity(datos['factura'], Factura)
    # El contenido pertenece a la emisión; estado y seguimiento sí evolucionan.
    historica = replace(historica, estado=factura.estado, track_id=factura.track_id)
    return historica, _snapshot_entity(datos['cliente'], Cliente), datos['emisor']


def seguimiento(factura, operacion):
    if operacion is not None:
        return operacion.resultado_entidad.get('trackId') or factura.track_id or 'Pendiente de recepción'
    return factura.track_id or 'Sin seguimiento registrado'
