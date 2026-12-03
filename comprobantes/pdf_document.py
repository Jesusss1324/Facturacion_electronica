"""Representación local multipágina del comprobante, con QR vectorial real."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, Table, TableStyle, KeepTogether
from .qr_document import dibujo_qr


def construir_pdf(context):
    stream = BytesIO()
    styles = getSampleStyleSheet()
    navy = colors.HexColor('#17324d')
    styles.add(ParagraphStyle('SmallECF', fontName='Helvetica', fontSize=8, leading=11, spaceAfter=3))
    styles.add(ParagraphStyle('LabelECF', parent=styles['SmallECF'], textColor=colors.HexColor('#526477')))
    styles.add(ParagraphStyle('TotalECF', fontName='Helvetica-Bold', fontSize=11, leading=15, textColor=navy))

    def texto(value, style='SmallECF'):
        return Paragraph(escape(str(value)), styles[style])

    factura, cliente, emisor = context['factura'], context['cliente'], context['emisor']
    operacion = context.get('operacion')
    firmado = bool(operacion and operacion.firma)
    story = [texto('Factura electrónica - entorno local', 'Title'),
             texto('SIN VALIDEZ FISCAL. Sin envío ni aceptación de DGII.', 'LabelECF'), Spacer(1, 4*mm)]
    if operacion is None:
        story.append(texto('Historial sin operación ni instantánea: datos actuales del directorio. El desglose sin conceptos originales es ilustrativo.', 'LabelECF'))
    left = [texto('EMISOR', 'LabelECF'), texto(emisor['razon_social'], 'Heading3'),
            texto('RNC: ' + emisor['rnc']), texto(emisor.get('direccion', ''))]
    right = [texto('RECEPTOR', 'LabelECF'), texto(cliente.nombre, 'Heading3'),
             texto('Identificación: ' + cliente.identificacion), texto(cliente.direccion)]
    info = Table([[left, right]], colWidths=[87*mm, 87*mm])
    info.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'),
                             ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 12)]))
    story += [info, Spacer(1, 4*mm), texto(f'Comprobante: {factura.e_ncf} | Tipo E{factura.tipo_ecf}', 'TotalECF'),
              texto(f"Fecha de emisión: {context['fecha_display']}"),
              texto('Condición de pago: ' + factura.condicion_pago_display),
              texto(f"Estado local: {operacion.get_estado_display() if operacion else context['estado'] + ' (demostración)'}"),
              texto('Seguimiento: ' + context['track_id']), Spacer(1, 4*mm)]
    rows = [[texto(v) for v in ('#', 'Concepto / descripción', 'Cant.', 'Precio DOP', 'Descuento DOP', 'ITBIS DOP', 'Total DOP')]]
    for i, item in enumerate(context['items'], 1):
        descripcion = '<b>' + escape(str(item['concepto'])) + '</b>'
        if item.get('exento_itbis'):
            descripcion += ' <i>(Exento de ITBIS)</i>'
        if item.get('descripcion'):
            descripcion += '<br/>' + escape(str(item['descripcion']))
        itbis_texto = 'Exento' if item.get('exento_itbis') else f"{item['itbis_liq']:.2f}"
        rows.append([texto(i), Paragraph(descripcion, styles['SmallECF']), texto(item['cantidad']),
                     texto(f"{item['precio']:.2f}"), texto(f"{item['descuento']:.2f}"),
                     texto(itbis_texto),
                     texto(f"{item['total_neto']:.2f}")])
    table = LongTable(rows, colWidths=[8*mm, 52*mm, 14*mm, 24*mm, 22*mm, 24*mm, 30*mm], repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#edf1f5')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6), ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4), ('LINEBELOW', (0, 0), (-1, 0), .6, navy),
        ('LINEBELOW', (0, 1), (-1, -1), .25, colors.HexColor('#e1e7ed')),
    ]))
    story += [table, Spacer(1, 5*mm)]
    totals = [[texto(label, 'LabelECF'), texto(f'{context[key]:.2f}', 'TotalECF' if key == 'monto_total' else 'SmallECF')]
              for label, key in [('Subtotal DOP', 'subtotal_bruto'), ('Descuento DOP', 'descuento_total'),
                                  ('Base gravada DOP', 'base_imponible'), ('Monto exento DOP', 'monto_exento'),
                                  ('ITBIS DOP', 'itbis_total'), ('Total DOP', 'monto_total')]]
    totals = Table(totals, colWidths=[43*mm, 35*mm])
    totals.setStyle(TableStyle([('ALIGN', (1, 0), (1, -1), 'RIGHT'),
                               ('LINEABOVE', (0, -1), (-1, -1), .6, navy), ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    qr = context.get('qr')
    verification = [texto('CONSULTA LOCAL', 'Heading3')]
    if qr:
        verification += [dibujo_qr(qr['url']),
            Paragraph('<link href="' + escape(qr['url'], {'"': '&quot;'}) + '">Abrir consulta local del comprobante</link>', styles['SmallECF']),
            texto('Requiere el equipo y la instalación donde se emitió. No es una consulta DGII.', 'LabelECF'),
            texto('SHA-256 del XML: ' + qr['sha256'], 'SmallECF')]
    else:
        verification += [texto('QR no disponible: no existe un XML persistido e íntegro para esta emisión.', 'LabelECF')]
    block = Table([[verification, totals]], colWidths=[96*mm, 78*mm])
    block.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'),
                              ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (0, 0), 10)]))
    signature = 'XML firmado con certificado de desarrollo (RSA-SHA256).' if firmado else 'Sin firma digital registrada.'
    closing = [block, Spacer(1, 3*mm), texto(context['cantidad_en_letras']), texto(signature, 'LabelECF')]
    if firmado:
        closing.append(texto('SHA-256 del certificado: ' + operacion.firma['sha256_certificado'], 'LabelECF'))
    story.append(KeepTogether(closing))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(navy)
        canvas.drawString(18*mm, 286*mm, factura.e_ncf + ' | Demostración local')
        canvas.setStrokeColor(colors.HexColor('#d4dee7'))
        canvas.line(18*mm, 282*mm, 192*mm, 282*mm)
        canvas.drawString(18*mm, 12*mm, 'Sin validez fiscal - sin aceptación DGII')
        canvas.drawRightString(192*mm, 12*mm, f'Página {doc.page}')
        canvas.restoreState()

    SimpleDocTemplate(stream, pagesize=A4, leftMargin=18*mm, rightMargin=18*mm,
                      topMargin=19*mm, bottomMargin=20*mm, title=f'Factura local {factura.e_ncf}',
                      author='Proyecto e-CF').build(
                          story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()
