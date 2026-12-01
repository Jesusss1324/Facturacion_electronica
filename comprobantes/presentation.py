"""Datos históricos comunes a las pantallas de un comprobante emitido."""
from dataclasses import replace

from frontend_data.configuration import get_emisor_info
from frontend_data.entities import Cliente, Factura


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
