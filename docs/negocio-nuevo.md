# Instalación vacía para un negocio nuevo

La limpieza del 16 de noviembre de 2026 dejó ambas bases sin datos comerciales. Se retiraron 128 facturas, 44 clientes, 234 eventos de demostración, 45 registros del padrón local y dos rangos de la entidad. No había operaciones, borradores ni recepciones adicionales en la instalación habitual.

El emisor queda en blanco. Los contadores locales E31/E32 comienzan en 1 y están desactivados, sin vencimiento configurado. Se retiraron de las rutas activas la clave, contraseña y certificado del emisor anterior y su confianza pública; quedan conservados en el respaldo cifrado previo. El mock conserva su estructura, sin contribuyentes ni rangos, con emisor autorizado vacío y procesamiento automático desactivado.

Se conservan esquema, migraciones, marcas que impiden recargar el demo, claves técnicas de instalación y cuentas administrativas existentes. Esta instalación no tenía cuentas, por lo que continúa disponible el alta del primer administrador. Las sesiones e intentos de acceso anteriores se vacían. No se eliminan respaldos, código, pruebas ni informes de evidencia de etapas anteriores.

## Configuración inicial

Desde la versión 1.1, el usuario sólo crea el primer administrador y guarda los datos
de su empresa. La firma y la numeración de demostración se preparan automáticamente.
El mock incluye reglas y casos predefinidos, sin administrador ni padrón editable por
el usuario. Los clientes se registran únicamente en facturación.

Los certificados y rangos son de demostración y no otorgan habilitación oficial DGII.

## Resguardos

Antes de vaciar se creó y verificó `.local/respaldos/antes-negocio-nuevo-20261116-112916.ecfbak`. La instalación vacía también tiene una copia verificada: `.local/respaldos/nuevo-negocio-vacio-20261116-113014.ecfbak`. Ambas utilizan la clave de recuperación existente, que debe protegerse por separado. Las evidencias de la limpieza y la comprobación posterior se guardan en `output/nuevo-negocio/`.

La operación conjunta usa una transacción SQLite con ambas bases adjuntas, claves foráneas activas y rollback journal en modo DELETE. Retira el material de firma dentro del procedimiento y lo repone si falla antes del commit. Los borrados utilizan `secure_delete`; no se promete borrado forense de copias, respaldos o del dispositivo físico. Se verificó que `migrate` y `cargar_demo` no repueblan las bases.

Para repetir deliberadamente esta operación destructiva en otra instalación, detén primero ambos servidores y utiliza el comando con una ruta nueva de respaldo:

```powershell
.\.venv\Scripts\python.exe manage.py preparar_negocio_nuevo --confirmar NUEVO_NEGOCIO --respaldo .local/respaldos/antes-de-otra-limpieza.ecfbak --clave-archivo .local/respaldos/clave-recuperacion.key
```

No se expone esta acción en una pantalla web. El respaldo previo es obligatorio y no se sobrescribe.

La verificación específica aprobó 27 pruebas en 24,261 segundos: limpieza transaccional, rollback ante falla de archivos, conservación del administrador, bloqueo de recarga demo y configuración del emisor autorizado en el mock. El registro está en `output/nuevo-negocio/pruebas.log`.
