"""QR de consulta local de una operación y su XML persistido."""
from hashlib import sha256
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

from django.conf import settings
from django.urls import reverse
from reportlab.graphics import renderSVG
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.units import mm


def datos_qr(operacion):
    if not operacion or not operacion.xml or not re.fullmatch(r'[0-9a-f]{64}', operacion.xml_sha256):
        return None
    if sha256(operacion.xml.encode('utf-8')).hexdigest() != operacion.xml_sha256:
        return None
    base = settings.LOCAL_VERIFICATION_BASE_URL.rstrip('/')
    url = urlsplit(base)
    if (url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost', '::1')
            or url.username or url.password or url.path or url.query or url.fragment):
        raise ValueError('LOCAL_VERIFICATION_BASE_URL debe ser una URL HTTP de loopback sin ruta ni credenciales.')
    # Validar también el puerto, sin confiar en Host de una petición del navegador.
    url.port
    path = reverse('comprobantes:verificar', kwargs={'operacion_id': operacion.id, 'huella': operacion.xml_sha256})
    return {'url': base + path, 'sha256': operacion.xml_sha256,
            'imagen_url': reverse('comprobantes:qr', kwargs={'pk': operacion.factura_id})}


def dibujo_qr(url, size=36 * mm):
    drawing = Drawing(size, size)
    drawing.add(Rect(0, 0, size, size, fillColor=colors.white, strokeColor=None))
    drawing.add(QrCodeWidget(url, barWidth=size, barHeight=size, barBorder=4, barLevel='M'))
    return drawing


def svg_qr(url):
    # Eliminar la declaración/DTD de renderSVG; el SVG es autónomo y sin recursos externos.
    root = ElementTree.fromstring(renderSVG.drawToString(dibujo_qr(url)))
    return ElementTree.tostring(root, encoding='utf-8', xml_declaration=True)
