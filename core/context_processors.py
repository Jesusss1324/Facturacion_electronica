from .navigation import INVOICE_STEPS, NAVIGATION, SCREENS


def interface(request):
    from django.conf import settings
    match = request.resolver_match
    screen = SCREENS.get(match.view_name) if match else None
    from usuarios.permissions import permitido, puede_emitir, es_admin
    return {
        'local_entity_panel_url': settings.LOCAL_ENTITY_URL + '/entidad/',
        'product_name': 'Facturación Electrónica',
        'navigation_items': [item for item in NAVIGATION if permitido(request.user, item.url_name)],
        'puede_emitir': puede_emitir(request.user),
        'es_administrador': es_admin(request.user),
        'screen': screen,
        'active_section': screen.section if screen else (
            'configuracion' if match and match.view_name == 'core:configuracion' else
            'usuarios' if match and match.view_name in {'usuarios:listado', 'usuarios:crear', 'usuarios:editar'} else ''),
        'invoice_steps': INVOICE_STEPS,
    }
