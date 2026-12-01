from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def historial_url(context, **changes):
    """Conservar filtros y codificar valores al navegar/exportar el historial."""
    params = context['request'].GET.copy()
    allowed = {'q', 'tipo_ecf', 'estado', 'origen', 'fecha_desde', 'fecha_hasta',
               'filtro', 'vista', 'mostrar', 'page', 'selected_id'}
    for key in list(params):
        if key not in allowed:
            params.pop(key)
    remove = changes.pop('remove', '')
    if remove:
        for key in (('fecha_desde', 'fecha_hasta') if remove == 'fecha' else (remove,)):
            params.pop(key, None)
        if remove in ('estado', 'tipo_ecf'):
            params.pop('filtro', None)
    for key, value in changes.items():
        if value is None or value == '':
            params.pop(key, None)
        else:
            params[key] = str(value)
    return '?' + params.urlencode()


@register.filter
def numero_decimal(value):
    return f'{value:,.2f}'


@register.filter
def moneda_rd(value):
    """Formato monetario compartido, sin convertir importes Decimal a float."""
    return f'RD$ {value:,.2f}'
