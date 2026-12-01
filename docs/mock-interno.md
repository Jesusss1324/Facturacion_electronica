# Mock interno preconfigurado (versión 1.1)

La aplicación pertenece al emisor, no a la autoridad. El usuario crea su administrador,
guarda los datos de su empresa y registra clientes sólo en facturación. No crea otra
cuenta, administra contribuyentes de una autoridad ni asigna rangos en el simulador.

Al guardar la empresa se crea el certificado local si no existe, se registra su confianza
pública y se prepara la numeración E31/E32. Se reutiliza el material existente y nunca
se retroceden contadores: se toma el mayor entre el siguiente guardado y el máximo
ya reservado o emitido más uno. No se borran facturas, recepciones ni documentos.
El arranque recupera esta preparación para instalaciones anteriores ya configuradas.

El catálogo y los límites fijos están en `dgii_mock/fixtures/preset_v1.json`. Son datos
sintéticos, no una descarga del padrón oficial DGII. El caso general admite una
identificación estructuralmente válida; hay casos fijos de contribuyente inactivo
(`103000037`) y receptor sin crédito fiscal (`00123450041`) para probar rechazos.
No se añaden clientes ni empresas a la base del mock al editar facturación.

La simulación sigue comprobando formato de identificación, XML/XSD, firma, totales,
secuencia y duplicados. Procesa automáticamente con un escenario normal fijo.
Las comprobaciones del catálogo se identifican como reglas del mock y no acreditan
consulta ni aprobación oficial. No se generan aceptaciones aleatorias.

Las rutas `/entidad/`, su acceso, padrón, rangos y acciones administrativas responden
404, incluso para un administrador de facturación. Los controles de rangos desaparecen
de Configuración y sus POST se rechazan. El servicio interno conserva sólo su función
de recibir y consultar comprobantes; no aparece en la navegación ni en el lanzador.
Los registros de configuraciones históricas permanecen en SQLite pero el perfil de
producto no los utiliza como política editable.

`facturacion_ecf.diagnostic_settings` mantiene explícitamente el perfil técnico para
pruebas históricas de fallos de transporte, padrón estricto y administración. Se usa con:

```powershell
.\.venv\Scripts\python.exe manage.py test --settings=facturacion_ecf.diagnostic_settings --noinput
```

Las nuevas pruebas de `core.tests_managed_mock` activan explícitamente el perfil de
producto y comprueban aislamiento, ausencia de controles, bloqueo de rutas, casos
predeterminados y conservación de certificados/contadores. El ejecutable fuerza
siempre el perfil de producto y no permite habilitar el perfil técnico desde el entorno.

La comprobación HTTP del ejecutable y del instalador configura empresa y clientes
mediante sus formularios reales, sin comandos de certificado ni escritura de fixtures
de padrón o rangos. Comprueba E31/E32 firmados, XML/PDF/QR, reinicio y respaldos.
