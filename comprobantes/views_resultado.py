from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.views import View

from frontend_data import get_repository
from frontend_data.entities import ResumenFactura
from .items import resumen_lineas


class ResultadoEmisionView(LoginRequiredMixin, View):
    """Resultados persistidos; los históricos sin operación no acreditan dictámenes."""
    http_method_names = ['get', 'head', 'options']
    template_name = 'comprobantes/resultado.html'

    def get(self, request, pk, *args, **kwargs):
        repository = get_repository()
        try:
            factura = repository.get_factura(pk)
        except KeyError as error:
            raise Http404('Factura no encontrada.') from error
        if repository.get_operacion_factura(factura.id) is not None:
            return HttpResponseRedirect(reverse('comprobantes:procesamiento', kwargs={'pk': factura.id}))
        try:
            cliente = repository.get_cliente(factura.cliente_id)
        except KeyError as error:
            raise Http404('Cliente no encontrado.') from error
        return render(request, self.template_name, {
            'factura': factura, 'cliente': cliente, 'resumen': ResumenFactura(factura, cliente),
            'desglose': resumen_lineas(factura.lineas) if factura.lineas else None,
        })
