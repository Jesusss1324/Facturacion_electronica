# Pruebas de extremo a extremo por HTTP

La suite `frontend_data.tests_e2e` recorre el circuito E31/E32 con los servidores Django de facturación y de la entidad en procesos independientes. Envía peticiones HTTP reales, con cookies de sesión, CSRF y formularios. No sustituye el repositorio, la firma, el transporte HTTP, el trabajador ni la validación de la entidad.

## Ejecución

Desde la raíz del proyecto, con las dependencias instaladas:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe manage.py test frontend_data.tests_e2e --noinput --verbosity 2
```

También se incluye al ejecutar la suite completa:

```powershell
.\.venv\Scripts\python.exe manage.py test --noinput
```

La prueba de cierre forzado espera el vencimiento real del bloqueo de 30 segundos. La suite E2E completa puede tardar unos minutos. El entorno debe permitir procesos secundarios y comunicación TCP por loopback; no necesita internet ni servicios externos.

## Aislamiento

Cada ejecución crea una instalación temporal `tmp/e2e-*`: dos bases SQLite, certificado de desarrollo, clave cifrada, contraseña y confianza propios, token de integración y registros de ambos servidores. Se migran y cargan allí los datos iniciales. Las rutas se transmiten mediante `FACTURACION_DB`, `ENTIDAD_DB`, `LOCAL_ENTITY_TOKEN_FILE`, `LOCAL_XML_SIGNING_DIR` y `LOCAL_XML_TRUST_DIR`.

No se usan los puertos normales 8000/8001 ni las bases y claves de la instalación del usuario. Los puertos se asignan dinámicamente. El servidor de facturación reutiliza la entidad iniciada por la prueba; la infraestructura conserva los identificadores de sus procesos y sólo termina éstos. Al finalizar, cierra las conexiones de lectura SQLite y elimina su directorio temporal, tanto si las pruebas pasan como si fallan.

El panel de la entidad se configura por HTTP con un administrador exclusivo de la instalación temporal. Los escenarios se cambian mediante sus formularios protegidos con CSRF. Las lecturas directas de SQLite son sólo comprobaciones; los borradores y las emisiones se crean por HTTP. La preparación inicial de los rangos adapta el vencimiento al año siguiente para no depender de las fechas fijas del conjunto demo.

## Escenarios y condiciones de cierre

1. **Flujo normal E31 y E32.** Acceso, tipo, receptor, datos, conceptos con caracteres XML, confirmación de totales y emisión. Se espera `validado_con_firma`, con `FIRMA` y `XSD_COMPLETO` correctos. Se consultan detalle, XML, PDF, seguimiento, resultado y panel de la entidad. El XML descargado debe coincidir byte por byte con el persistido y recibido. El E31 incluye 35 conceptos y exige PDF multipágina. El QR se lee desde los píxeles del PDF y su consulta debe devolver HTTP 200 con la huella del XML. Se verifica el bloqueo del borrador emitido.
2. **Respuesta perdida.** La entidad guarda la recepción y responde HTTP 504 según su escenario de diagnóstico. El trabajador consulta y recupera el TrackId existente; sólo hay un POST de recepción.
3. **Conexión cortada antes de la recepción.** Un relay TCP/HTTP exclusivo de pruebas recibe el intento y cierra la conexión sin entregarlo a la entidad. Se exige una consulta HTTP 404 «No recibido» antes de otro POST y los dos intentos deben contener exactamente los mismos bytes.
4. **Entidad indisponible.** Con HTTP 503, no existe recepción ni se repite el POST mientras las consultas sigan siendo inciertas. Al restaurar la disponibilidad se exige confirmar la ausencia de recepción antes de reenviar el mismo documento.
5. **Cierre forzado del emisor después de entregar el XML.** El relay retiene la respuesta real de recepción. Se termina el proceso de facturación y se inicia de nuevo. Debe respetar el token de bloqueo aún vigente y, tras su vencimiento real, consultar la recepción. Se mantienen factura, número, XML y TrackId, sin otro POST de recepción. No se adelanta el reloj ni se modifica el bloqueo en SQLite.
6. **Reinicio de la entidad con procesamiento pausado.** Se conserva una recepción en estado `recibido`, se termina y reinicia el proceso de la entidad y se habilita su trabajador desde el panel. Debe validar la recepción original.
7. **Emisiones HTTP simultáneas.** Cuatro sesiones envían al mismo tiempo el mismo borrador. Todas deben recuperar la misma factura, con una sola operación, recepción y reserva de secuencia.
8. **Controles reales y rechazo de firma no confiable.** Se comprueba acceso anónimo, POST sin CSRF y huella incorrecta sin consumir secuencia. Después se retira temporalmente el certificado público del almacén de pruebas: la entidad debe rechazar el documento con `FIRMA` en error y el detalle debe mostrar el motivo guardado. La confianza se restaura al terminar el escenario.
9. **Historial después de editar el cliente.** Se emite y valida un comprobante, se modifica el nombre del cliente desde su formulario HTTP y se comprueba que el expediente y el CSV sigan mostrando el receptor de la instantánea de emisión. La exportación debe identificar su origen y conservar el TrackId registrado. Se restaura el cliente al finalizar para mantener independientes los demás escenarios.
10. **Respaldo y restauración.** Se respaldan ambos servidores activos con E31/E32 firmados y una recepción pausada. Se detiene el origen, se verifica y restaura la copia en otra carpeta y se arranca la recuperación. Debe conservar XML, hashes, TrackId y certificado, retomar la recepción pendiente y emitir los siguientes números sin duplicar borradores anteriores. [Procedimiento y evidencias](respaldo-restauracion.md).
11. **Usuarios, permisos y configuración.** Un administrador crea cuentas de emisor y consulta por HTTP. Se comprueban lecturas/descargas permitidas y accesos/POST prohibidos; después se cambia el nombre comercial, se emite como el nuevo emisor y se verifica el operador y la configuración en la instantánea. Se desactiva la cuenta de consulta y su sesión deja de funcionar. Volver a cambiar la configuración no modifica el XML ni la instantánea emitida.

En las emisiones completadas se compara el XML entre las dos bases, su SHA-256, la relación única borrador-factura y el avance exacto del contador del tipo correspondiente. Ninguna prueba convierte una validación local en aprobación DGII.

## Alcance

Estas pruebas verifican el circuito de servidor a servidor y los formularios HTML mediante HTTP real, incluida la decodificación del QR renderizado y su consulta local. No ejecutan JavaScript en un navegador ni acreditan servicios oficiales DGII. RFCE continúa pendiente. La suite específica `comprobantes.tests_qr` añade 100 líneas, paginación, privacidad y detección de referencias incorrectas o XML alterado.

La infraestructura y el relay están en `frontend_data/e2e_support.py`; los escenarios y sus aserciones, en `frontend_data/tests_e2e.py`. El relay no forma parte del servidor de aplicación ni se inicia fuera de las pruebas.

Los servidores HTTP de prueba utilizan cuentas SQL reales con las contraseñas cifradas por hash mediante la configuración normal de Django. Los certificados, sesiones y credenciales son exclusivos de la instalación temporal. Algunas pruebas heredadas de interfaz usan un hasher rápido únicamente en su clase de pruebas para crear cuentas de fixture; las pruebas de seguridad y los servidores HTTP conservan el hasher normal.

## Resultado de verificación

Antes de la ampliación PDF/QR se verificaron 286 pruebas, incluidas las ocho E2E. El resultado vigente de la ampliación se conserva en `output/pdf/resultado-pruebas.json`, `output/pdf/pruebas-completas.log` y el Informe 3 generado por `scripts/actualizar_evidencias.py`. La instalación de prueba usa bases y credenciales temporales.

El cierre posterior del historial aprobó 301 pruebas, incluidos nueve escenarios E2E, en 164,916 segundos. Ese resultado y el cambio de trazabilidad están documentados en [historial-trazabilidad.md](historial-trazabilidad.md); las evidencias PDF anteriores conservan su ejecución original de 292 pruebas.

El cierre de respaldo/restauración aprobó 318 pruebas, incluidos diez escenarios HTTP, en 281,909 segundos. El registro y el resultado vigentes de este cierre están en `output/respaldo/pruebas-completas.log` y `output/respaldo/resultado-pruebas.json`; las evidencias PDF conservan su ejecución anterior.

El cierre de usuarios y configuración aprobó 331 pruebas, incluidos once escenarios HTTP, en 424,626 segundos. Sus registros están en `output/usuarios-configuracion/`; los resultados anteriores se conservan como evidencias de sus propias etapas.
