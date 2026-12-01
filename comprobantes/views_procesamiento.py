from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View

from frontend_data import get_repository
from .presentation import datos_comprobante


class EmitirComprobanteView(LoginRequiredMixin, View):
    """Acción POST para reservar y preparar la emisión local de un borrador."""
    http_method_names = ['post', 'options']

    def post(self, request, *args, **kwargs):
        repository = get_repository()
        borrador_id = kwargs.get('borrador_id')
        try:
            borrador = repository.get_borrador(borrador_id)
        except KeyError as error:
            raise Http404('Borrador no encontrado.') from error

        huella = request.POST.get('huella', '')

        try:
            factura = repository.emitir_factura(borrador_id, huella=huella or None, usuario=request.user)
        except ValueError as error:
            messages.error(request, str(error))
            return HttpResponseRedirect(
                reverse('comprobantes:revision', kwargs={'borrador_id': borrador_id})
            )

        operacion = repository.get_operacion_factura(factura.id)
        if operacion is not None:
            from frontend_data.emission import procesar_pendientes
            procesar_pendientes(operacion_id=operacion.id)

        messages.success(request, f'Operación guardada para {factura.e_ncf}; puedes consultar su estado.')
        return HttpResponseRedirect(
            reverse('comprobantes:procesamiento', kwargs={'pk': factura.id})
        )


class ProcesamientoFacturaView(LoginRequiredMixin, View):
    """Pantalla UI-13: Monitoreo y procesamiento de la emisión e-CF."""
    http_method_names = ['get', 'head', 'options']
    template_name = 'comprobantes/operacion.html'

    def get(self, request, *args, **kwargs):
        repository = get_repository()
        pk = kwargs.get('pk')
        try:
            factura = repository.get_factura(pk)
            factura, cliente, _, operacion = datos_comprobante(repository, factura)
        except KeyError as error:
            raise Http404('Factura o cliente no encontrado.') from error

        if operacion is not None:
            return render(request, self.template_name, {
                'factura': factura, 'cliente': cliente, 'operacion': operacion})

        return HttpResponseRedirect(reverse('comprobantes:resultado', kwargs={'pk': factura.id}))


class EstadoOperacionView(LoginRequiredMixin, View):
    http_method_names = ['get', 'head', 'options']

    def get(self, request, pk):
        operacion = get_repository().get_operacion_factura(pk)
        if operacion is None:
            raise Http404('Operación no encontrada.')
        response = JsonResponse({'id': str(operacion.id), 'estado': operacion.estado,
                                 'e_ncf': operacion.e_ncf})
        response['Cache-Control'] = 'no-store'
        return response


class ReanudarOperacionView(LoginRequiredMixin, View):
    http_method_names = ['post', 'options']

    def post(self, request, pk):
        from django.db import transaction
        from django.utils import timezone
        from frontend_data.emission import procesar_pendientes
        from frontend_data.models import OperacionEmision
        with transaction.atomic():
            operacion = OperacionEmision.objects.filter(factura_id=pk).first()
            if operacion is None:
                raise Http404('Operación no encontrada.')
            if operacion.estado in ('pendiente', 'consultar'):
                operacion.proximo_intento = timezone.now()
                operacion.save(update_fields=['proximo_intento'])
        procesar_pendientes(operacion_id=operacion.id)
        from frontend_data.entity_client import integrar_pendientes
        integrar_pendientes(operacion_id=operacion.id)
        return HttpResponseRedirect(reverse('comprobantes:procesamiento', kwargs={'pk': pk}))
