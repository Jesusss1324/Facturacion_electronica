# Usuarios, permisos y configuración de la instalación local

## Primer acceso

Ejecuta las migraciones y arranca el servidor como se indica en el README. Una instalación sin cuentas abre automáticamente **Configuración de inicio**, sin un enlace de registro en la pantalla de acceso:

1. **Administrador:** el propietario elige sus credenciales en `/acceso/configurar/`. La cuenta queda autenticada y se continúa con la empresa. La comprobación y creación se serializan en una transacción. Una vez que existe cualquier usuario se cierra la creación inicial de cuentas.
2. **Empresa:** `/configuracion/` muestra el segundo paso, sin navegación del sistema. Solicita RNC/cédula, razón social y dirección, con los demás datos como opcionales. Al guardar prepara la firma y la numeración de pruebas y abre el inicio. Si la preparación falla, conserva los datos y permite reintentar; no marca el asistente como terminado hasta completarla.

Si se cierra el navegador o la sesión después del primer paso, se inicia sesión con la cuenta ya creada y se retoma la empresa. El administrador no puede abrir los módulos internos hasta completar este paso. Las instalaciones que ya tienen cuenta y empresa configuradas mantienen el acceso habitual y la pantalla normal de Configuración. No hay contraseña predeterminada ni acceso de demostración, tampoco con DEBUG activado.

Si ya hay cuentas, se conservan sus contraseñas y perfiles. Un superusuario de Django también puede administrar la aplicación. Para recuperación administrativa local está disponible `python manage.py createsuperuser` o `python manage.py changepassword NOMBRE`, desde una terminal con acceso a los archivos del equipo. No elimines usuarios para reabrir la configuración inicial.

## Perfiles

- **Administrador:** clientes, emisión, consulta/descarga, auditoría, administración de usuarios y configuración.
- **Emisor:** clientes, borradores, emisión, recuperación de operaciones y consulta/descarga de documentos. No administra cuentas, configuración ni auditoría.
- **Consulta:** lectura de inicio, clientes, historial, seguimiento, XML, PDF y marco legal. No abre ni modifica el asistente de emisión y no ejecuta acciones POST sobre clientes o comprobantes.

Los permisos se aplican en el servidor, incluso con una URL o POST escrito manualmente. Los administradores se gestionan desde Usuarios. No se habilita el panel de Django para cuentas de la aplicación: éste conserva sus propios requisitos de staff/permisos. Un administrador de aplicación no puede editar ni restablecer contraseñas de cuentas staff/superusuario; esas cuentas requieren un superusuario.

El código histórico de rol `receptor` pasa a mostrarse como Consulta. Es un perfil interno que puede leer los documentos de **toda la empresa**, no un portal externo limitado a un cliente. La instalación sigue siendo de una sola empresa, con borradores compartidos entre emisores.

## Sesiones, contraseñas y auditoría

Se utiliza autenticación de Django, contraseñas con hash y validadores de robustez, sesiones SQL de hasta ocho horas y cierre al terminar el navegador. Cerrar sesión elimina la sesión en servidor. La desactivación, cambio de perfil y edición administrativa revocan sesiones previas mediante una versión de sesión; se preserva únicamente la sesión del administrador que edita su propia cuenta. No se permite desactivar o degradar la propia cuenta ni dejar la aplicación sin administrador activo.

Cada usuario puede cambiar su contraseña indicando la actual. El administrador puede restablecerla con confirmación. No se muestran ni registran contraseñas; el restablecimiento registra sólo que se efectuó. Cinco fallos por combinación de usuario/IP bloquean esa combinación durante diez minutos, con almacenamiento persistente y respuesta HTTP 429. El control está pensado para la instalación local; no sustituye controles de un despliegue público.

La instalación genera un secreto aleatorio bajo `.local/django-secret.key` (junto a la credencial de entidad si se ha cambiado su ruta). Se conserva entre reinicios; también se admite `DJANGO_SECRET_KEY` explícito. No publiques esa carpeta. El respaldo cifrado conserva el secreto efectivo. La migración de acceso invalida las cookies antiguas de demostración.

Se registran los accesos correctos, cambios de cuentas y de configuración en la bitácora, módulo Administración del sistema. La reserva de una emisión nueva conserva ID, nombre de usuario y rol del operador en la instantánea, y su evento de auditoría identifica a ese usuario. Los pasos automáticos del trabajador siguen identificados como Sistema. Los documentos anteriores no reciben una atribución inventada.

## Configuración

En el producto 1.1 el administrador sólo guarda los datos de su empresa. La firma
y la numeración de pruebas se preparan automáticamente. No aparecen controles
para administrar la autoridad simulada, certificados ni rangos. Las opciones técnicas
de rangos y firma descritas a continuación corresponden al perfil de diagnóstico.

Sólo un administrador puede abrir `/configuracion/` o guardar sus formularios.

- **Emisor:** identificación con comprobación estructural, razón social, nombre comercial, direcciones, teléfono, correo, actividad y ubicación/sucursal. La identificación debe corresponder al certificado instalado. La comprobación no acredita registro real ante DGII.
- **Rangos locales E31/E32:** siguiente número, límite, vencimiento y activación. No se permite retroceder, reutilizar reservas/números históricos ni activar un rango vencido. La pantalla comprueba una revisión de los datos para impedir que una pestaña antigua sobreescriba una emisión concurrente. Aumentar el siguiente número deja los números intermedios sin utilizar; revisa cuidadosamente el valor.
- **Firma e integración:** estado del certificado público, su huella y vencimiento, URL de entidad y consulta QR. No se muestran claves privadas, contraseñas ni credenciales. Las URL se configuran en el arranque mediante las variables documentadas; no se redirige la entidad desde un formulario web.

Los rangos, padrón y administrador de la entidad son independientes. No se sincronizan automáticamente al editar el emisor o los rangos de facturación: deben concordar para que una emisión sea validada. Los rangos siguen siendo de desarrollo y no representan autorizaciones DGII.

La instalación/renovación de certificados usa los comandos `crear_certificado_desarrollo` y `confiar_certificado` descritos en `entidad-local.md`. No sobrescribas claves existentes ni renueves con trabajos antiguos pendientes que requieran ese certificado. Importación PFX/P12, certificados oficiales y producción DGII continúan fuera del circuito local.

Cambiar configuración afecta futuras reservas de emisión. Las facturas con operación conservan emisor, receptor, importes, XML y firma históricos. El historial de demostración sin operación conserva las limitaciones indicadas en `historial-trazabilidad.md`.

## Actualización y respaldo

La migración `usuarios.0002` agrega la versión de sesión y los intentos de acceso; no borra cuentas ni documentos. Después de actualizar, genera y verifica un respaldo nuevo: los respaldos anteriores requieren la versión anterior del software por su huella de migraciones. Las cuentas, hashes, perfiles, sesiones, intentos de acceso y auditoría están en la base principal y quedan incluidos en los nuevos respaldos cifrados. Protege las copias y la clave por separado.

La validación combina pruebas de autenticación, roles, sesiones, CSRF, contraseñas, contador/formulario concurrente y el circuito HTTP con usuarios SQL. Referencias de implementación: [autenticación y sesiones Django](https://docs.djangoproject.com/en/6.0/topics/auth/default/), [validación de contraseñas Django](https://docs.djangoproject.com/en/6.0/topics/auth/passwords/).

El cierre del 16 de noviembre de 2026 aprobó **331 pruebas en 424,626 segundos**, con 19 casos específicos de usuarios/configuración y once escenarios HTTP. El registro y el resultado están en `output/usuarios-configuracion/pruebas-completas.log` y `resultado-pruebas.json`. Las comprobaciones de Django y de migraciones pendientes no detectaron errores.

Se generó y verificó `.local/respaldos/facturacion-20261116-105215.ecfbak` después de aplicar las migraciones. La comprobación adicional `output/usuarios-configuracion/comprobacion-instalacion.json` acredita restauración temporal, ocho archivos con hashes idénticos, ambos servidores HTTP 200, cierre de procesos y bases originales sin modificar durante esa comprobación. La copia habitual conserva las 128 facturas y todavía no contiene cuentas: el propietario debe elegir las credenciales del primer administrador. La recuperación con cuentas existentes y documentos firmados se demuestra en el escenario HTTP aislado de respaldo.
