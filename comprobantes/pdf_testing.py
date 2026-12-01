"""Comprobación del QR a partir de los píxeles del PDF, no de sus metadatos."""


def leer_qr_pdf(raw):
    import pypdfium2 as pdfium
    import zxingcpp
    document = pdfium.PdfDocument(raw)
    try:
        # El bloque de consulta está al cierre del comprobante, también en multipágina.
        page = document[len(document) - 1]
        try:
            bitmap = page.render(scale=3)
            try:
                return [r.text for r in zxingcpp.read_barcodes(bitmap.to_pil())]
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        document.close()
