# PDF, QR y actualización de evidencias

## Uso en la instalación habitual

Emitir un comprobante nuevo con el material de firma configurado. El detalle y el visor muestran su QR cuando el trabajador ha guardado el XML. Descargar el PDF incorpora el mismo destino mediante un QR vectorial de 36 mm con cuatro módulos de margen, corrección de errores M y enlace pulsable.

El origen predeterminado es `http://127.0.0.1:8000`. Si el servidor usa otro puerto, configurar `LOCAL_VERIFICATION_BASE_URL` antes de arrancarlo. Sólo se admite una URL HTTP de loopback, sin ruta, credenciales ni parámetros. El origen no se toma de la cabecera Host del navegador. Una dirección loopback funciona en el equipo del servidor: escanear con un teléfono no hace accesible esa instalación desde el teléfono.

El QR contiene una URL con UUID de operación y SHA-256 del XML. La consulta no requiere iniciar sesión y muestra sólo referencia, emisor, monto, estado y presencia o resultado guardado de firma. No publica datos del receptor ni permite descargar el XML sin autenticación. Los resultados no se almacenan en caché y la consulta no modifica operaciones. Una referencia inexistente devuelve 404; si el XML guardado cambia devuelve 409 y no confirma integridad. No se vuelve a firmar ni se reservan secuencias por consultar.

La comprobación identifica el documento guardado. No analiza un PDF, una fotografía o un XML externo presentado por el lector. Tampoco concede validez fiscal ni consulta DGII. El historial de demostración sin XML persistido muestra «QR no disponible».

## Contenido y paginación

El PDF usa datos históricos del emisor, receptor, conceptos e importes. Incluye descripción, cantidad, precio, descuento, ITBIS y total por línea; condición de pago, estado y seguimiento locales; suma de importes y cantidad en letras; huellas de XML y certificado cuando corresponden. El estado sigue siendo información viva de la operación, no una aprobación fiscal.

Las cabeceras de tabla se repiten cuando continúan los conceptos, el e-NCF y la numeración se imprimen en todas las páginas, y el bloque final de QR/totales se mantiene unido. La vista HTML es continua y ya no afirma «Página 1 de 1».

## Pruebas reproducibles

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe manage.py test comprobantes.tests_qr --noinput
.\.venv\Scripts\python.exe scripts/actualizar_evidencias.py
```

El primer módulo cubre E31/E32, decodificación desde el PDF renderizado, enlace pulsable, 100 líneas sin perder conceptos ni totales, numeración, estabilidad ante cambios de datos, autenticación, privacidad e integridad. La prueba E2E normal recorre los formularios de ambos servidores, emite E31 con 35 líneas y E32 con una, descarga los documentos, lee sus QR y consulta sus referencias por HTTP real.

El comando de actualización ejecuta la suite completa y guarda en `output/pdf/`:

- Informe 3 con fecha, resultado observado, alcance y pendientes.
- `evidencia-e31-qr.pdf` y `evidencia-e32-qr.pdf`, descargados del servidor temporal.
- XML firmados y manifiestos JSON con huellas, URL decodificada, páginas y comprobaciones.
- Resultado JSON de la suite, registro completo y vistas PNG de cada página.

La exportación E2E sólo se activa mediante `E2E_EVIDENCE_DIR`, limitada a una subcarpeta de `output/`. Sin esa opción la suite no publica muestras. La infraestructura sigue eliminando las bases, contraseñas, claves y tokens de prueba; sólo se exportan documentos de demostración y resultados. Las URLs QR de las muestras dejan de estar activas al eliminar la instalación temporal. El manifiesto conserva la evidencia de lectura y HTTP 200 obtenida mientras estaban activas.

`scripts/actualizar_evidencias.py --solo-informe` permite regenerar la maquetación y las vistas a partir del resultado guardado; no ejecuta ni acredita una nueva corrida. La revisión visual de los PNG debe acompañar cualquier cambio de diseño del generador.

La composición del Informe 3 se mantiene en `scripts/informe3.py` y continúa las cinco secciones del Informe 2: línea de tiempo, tareas completadas, tareas abiertas, hitos/riesgos y asignación de responsabilidades. Se conservan los quince IDs detallados del informe anterior y se agregan cinco ampliaciones, aclarando la diferencia con su cabecera de 16 tareas. La defensa permanece abierta mientras no exista evidencia de cierre.

La ejecución completa compara las huellas de ambas bases habituales antes y después, comprueba sus migraciones aplicadas e incluye un inventario sin datos personales en `resultado-pruebas.json`. Las evidencias E31/E32 se generan sólo en las bases temporales; no repueblan la instalación vacía del negocio. Los manifiestos de muestra incluyen fecha UTC, operación, TrackId, resultado local y metadatos públicos de la firma.

Los informes anteriores se conservan como históricos. Este cierre sustituye su afirmación de QR ya terminado por evidencias comprobables de un QR local funcional. Continúan pendientes RFCE, certificados oficiales/confianza pública y revocación, servicios DGII, pruebas de JavaScript en navegador y empaquetado Windows.

## Cierre verificado del 16 de noviembre de 2026

La suite completa aprobó **292 pruebas en 169,416 segundos**. Configuración sin incidencias y sin migraciones pendientes. Se exportaron E31 con tres páginas y E32 con una, con QR decodificado y consulta HTTP 200 durante la ejecución. El Informe 3 tiene dos páginas. Se revisaron visualmente las seis páginas renderizadas sin observar recortes, superposiciones ni pérdida de totales o del bloque QR. Los registros y manifiestos están en `output/pdf/`.

## Actualización del 17 de noviembre de 2026

Se regeneraron el Informe 3 y ambas evidencias tras aprobar **337 pruebas en 347,307 segundos**, incluidos once escenarios HTTP. El informe continúa las cinco secciones y las dos páginas del Informe 2 e incorpora usuarios, configuración, respaldo, trazabilidad y preparación del negocio nuevo. Se registran 20 tareas trazables, 19 cerradas en el alcance local y la documentación/defensa abierta por falta de evidencia de su cierre académico.

E31 conserva tres páginas y E32 una. Ambos documentos se descargaron de la instalación temporal, con firma y XSD completo correctos; se decodificaron los QR y se obtuvo HTTP 200. Se revisaron las seis páginas finales. Las huellas de ambas bases habituales coincidieron antes y después: continúan vacías y con las secuencias desactivadas. `paquete-evidencias.json` identifica los archivos finales y sus SHA-256; las URL QR temporales no son destinos de consulta permanentes.
