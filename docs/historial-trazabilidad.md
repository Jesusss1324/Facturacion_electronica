# Historial, demostración y trazabilidad

## Datos utilizados

Las facturas con una `OperacionEmision` se presentan como «Emisión local». Listado, tabla, expediente, búsqueda y CSV toman factura, receptor y emisor de la instantánea reservada al emitir. El estado y el TrackId permanecen vivos y proceden de los datos guardados de la operación. Las operaciones se cargan en una sola consulta, sin una consulta adicional por factura.

Los registros sin operación se presentan como «Demostración / sin operación». Esto incluye el conjunto inicial; la ausencia de operación no prueba el origen de una importación posterior. No se reconstruyen supuestas instantáneas a partir de los datos demo. Se conserva el registro existente y se informa que emisor y receptor corresponden al directorio y configuración actuales. Los estados almacenados no acreditan decisiones fiscales.

Si no hay conceptos originales, el expediente no inventa un servicio ni una base imponible. El detalle y las representaciones demo XML/PDF señalan sus limitaciones; cualquier desglose proporcional es ilustrativo, no evidencia de conceptos originales. Sin XML guardado no se genera QR.

## Resultados y seguimiento

Las emisiones con operación siguen mostrando su seguimiento y comprobaciones reales. Los registros sin operación tienen un resultado histórico de sólo lectura: estado y TrackId almacenados, si los hay, y ausencia expresa de dictamen y evidencia de firma. No se generan respuestas XML, códigos MCK/RN, aceptación, habilitación del receptor ni firma válida a partir del ID.

La ruta de procesamiento de un registro sin operación redirige al resultado histórico. Se retiraron el antiguo pipeline visual simulado y sus respuestas automáticas. Los parámetros `simular_estado`, `estado` y `simular_error` no cambian el estado presentado en las páginas históricas ni persisten cambios. Los identificadores de seguimiento ausentes ya no se completan aritméticamente.

## Filtros y exportaciones

El filtro de origen permite separar emisiones locales y registros sin operación. Se conservan búsqueda, fechas, tipo, estado, origen y tamaño de página al cambiar de vista, seleccionar expediente, paginar o exportar. Los valores se codifican como parámetros de URL; las fechas se interpretan y muestran según America/Santo_Domingo, también en CSV.

El CSV distingue estado local/histórico, TrackId almacenado, origen y fuente de datos, e incluye RNC y razón social del emisor correspondiente. Los campos del receptor y del emisor se congelan para operaciones con instantánea. Se escribe una sola marca UTF-8 BOM para facilitar la apertura en aplicaciones de escritorio.

Este cambio no elimina, vuelve a cargar ni modifica los datos demo, las facturas, secuencias o XML firmados de la instalación. No requiere migraciones.

## Verificación

```powershell
.\.venv\Scripts\python.exe manage.py test comprobantes.tests_historial_persistente comprobantes.tests_historial comprobantes.tests_resultado comprobantes.tests_procesamiento --noinput
.\.venv\Scripts\python.exe manage.py test --noinput
```

Las regresiones SQL cubren edición posterior de cliente/emisor, búsqueda histórica, CSV e instantáneas, fechas en el cambio de día UTC, privacidad de los datos de origen, ausencia de conceptos inventados, conservación de filtros, estados no terminales y lecturas sin escrituras ni consultas por fila. El escenario E2E edita el cliente mediante HTTP real después de emitir y valida el historial y el CSV antes de restaurar el cliente de prueba. Las bases y credenciales de ese escenario son temporales.

Los informes y PDF de fases anteriores conservan el resultado de su ejecución original. No se regeneran retroactivamente para atribuirles las pruebas nuevas.

El cierre del 16 de noviembre de 2026 aprobó **301 pruebas en 164,916 segundos**, incluidos los nueve escenarios E2E. La configuración se comprobó sin incidencias y no se requieren nuevas migraciones. También se renderizó y revisó el PDF de un registro histórico para verificar la legibilidad de las advertencias y del desglose ilustrativo.
