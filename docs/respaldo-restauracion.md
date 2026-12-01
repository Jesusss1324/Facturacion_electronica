# Respaldo y restauración comprobados

El respaldo de la instalación local es un archivo `.ecfbak` cifrado y autenticado con AES-256-GCM. La clave se deriva mediante scrypt; no se escribe en el archivo de respaldo ni en los registros. Sin esa clave no hay recuperación. No se publica una copia si falla alguna validación.

## Qué conserva

- Ambas bases SQLite: clientes, configuración, borradores, facturas, operaciones, XML originales, huellas, secuencias, recepciones, TrackId, padrón, rangos, administrador y auditoría de la entidad.
- Credencial de comunicación entre servidores, clave privada de firma con su contraseña, certificado y certificados públicos de confianza, cuando existen. El material de firma incompleto se rechaza.
- La clave de sesiones de Django y las URL originales, dentro del contenido cifrado.
- Un manifiesto con fecha UTC, tamaños, SHA-256 por archivo, versión de migraciones y conteos.

Los PDF se vuelven a generar desde los registros restaurados. El respaldo no incluye copias externas de PDF/CSV, logs, otros respaldos, código fuente, Python ni dependencias. Conserva una copia del software y sus dependencias correspondientes: la restauración exige la misma huella de migraciones. No crea ni renueva certificados vencidos.

## Crear y verificar

Desde la carpeta del proyecto, con las bases inicializadas:

```powershell
# Una sola vez: no sobrescribe una clave existente.
.\.venv\Scripts\python.exe manage.py generar_clave_respaldo --archivo .local/respaldos/clave-recuperacion.key

# Usa un nombre nuevo para cada copia.
.\.venv\Scripts\python.exe manage.py respaldar_instalacion --salida .local/respaldos/copia-20261116.ecfbak --clave-archivo .local/respaldos/clave-recuperacion.key
.\.venv\Scripts\python.exe manage.py verificar_respaldo --archivo .local/respaldos/copia-20261116.ecfbak --clave-archivo .local/respaldos/clave-recuperacion.key
```

También se puede omitir `--clave-archivo`: se solicita una contraseña sin mostrarla, de al menos 16 bytes, con confirmación al crear el respaldo. No pases la contraseña como argumento de terminal. Los comandos sólo muestran fecha, conteos y siguientes secuencias.

La copia usa la API de respaldo de SQLite, con los escritores de ambas bases bloqueados mientras se capturan las dos instantáneas. Los lectores siguen disponibles y las escrituras pueden esperar brevemente. Si no obtiene los bloqueos o excede el plazo de copia, falla sin publicar un respaldo parcial. No copies directamente archivos SQLite abiertos, ni sus WAL por separado. Evita cambiar certificados o credenciales durante la copia.

Se comprueban integridad SQLite, claves foráneas, migraciones pertinentes para cada base, relación factura/reserva/borrador, hashes de XML, vínculos de TrackId y que los contadores superen los números ya guardados. Se verifica también que clave privada, contraseña y certificado correspondan. La verificación no repara datos ni cambia contadores.

## Recuperar y arrancar

Detén primero la instalación de origen antes de usar la recuperada para emitir. La restauración sólo admite una carpeta **nueva** y nunca reemplaza una instalación existente, aunque la carpeta esté vacía.

```powershell
.\.venv\Scripts\python.exe manage.py restaurar_instalacion --archivo .local/respaldos/copia-20261116.ecfbak --destino .local/recuperada-20261116 --clave-archivo .local/respaldos/clave-recuperacion.key
.\.venv\Scripts\python.exe manage.py iniciar_instalacion --directorio .local/recuperada-20261116 --puerto 8000 --puerto-entidad 8001
```

`iniciar_instalacion` usa las bases y certificados recuperados, configura las URL de loopback y arranca ambos servidores. Exige dos puertos distintos y libres; no adopta ni termina procesos ajenos. Ctrl+C cierra ambos procesos que inició. Los logs quedan dentro de la carpeta recuperada. Si falla un servidor, se cierra el otro. Sigue siendo el servidor de desarrollo local de Django.

Abre `http://127.0.0.1:8000/` y `http://127.0.0.1:8001/entidad/`. Se conservan las credenciales administrativas de la entidad. Comprueba historial, XML, PDF/QR, estado de recepciones pendientes y siguientes secuencias antes de continuar. Los bloqueos de trabajadores aún vigentes se respetan hasta su vencimiento. El certificado conserva su identidad y vigencia originales.

No uses el `runserver` habitual para abrir la recuperación: por defecto apuntaría a las bases de origen. Si cambias los puertos, los PDF nuevos tendrán las URL nuevas; los QR de PDF previamente distribuidos conservarán sus destinos originales.

## Evitar retrocesos y pérdida de datos

Cuando la instalación de origen sigue disponible con la misma credencial, restaurar y arrancar rechazan un respaldo cuyos contadores sean inferiores a los actuales. Es una defensa frente a retrocesos conocidos, no una conciliación externa. Si el origen se perdió, el programa no puede descubrir emisiones posteriores al respaldo: recupera y concilia esos documentos antes de volver a emitir. Nunca mantengas origen y copia restaurada emitiendo simultáneamente.

La copia sólo contiene lo guardado hasta su fecha. Establece la frecuencia según la pérdida de datos admisible y realiza una copia adicional después de cambios importantes o de certificados. Este trabajo no agrega un planificador automático ni almacenamiento remoto.

Copia el archivo **cifrado** a otro medio/equipo y conserva la clave de recuperación en un lugar separado y protegido. Una copia y su clave en el mismo disco no protegen frente a pérdida del equipo. `.local/` está excluido de Git. El programa solicita permisos privados; en Windows `chmod` no sustituye las ACL de NTFS: usa una carpeta privada del usuario y protege también el destino de restauración, que contiene datos y claves descifrados.

La verificación y restauración usan archivos temporales privados y los eliminan al finalizar normalmente. Una interrupción forzada o fallo del equipo puede dejar temporales `.respaldo-*`, `.verificar-*` o `.restaurar-*` con datos descifrados; protégelos y retíralos después de comprobar que no hay una operación activa. Una restauración completa lleva `instalacion.json`; no arranques una carpeta sin esa marca.

## Evidencias y repetición

```powershell
.\.venv\Scripts\python.exe manage.py test frontend_data.tests_backup --noinput --verbosity 2
.\.venv\Scripts\python.exe manage.py test frontend_data.tests_e2e.FlujoCompletoHTTPTests.test_backup_restore_starts_recovered_installation_preserves_documents_and_emits_next_numbers --noinput --verbosity 2
.\.venv\Scripts\python.exe manage.py test --noinput
```

Las pruebas unitarias cubren cifrado, alteración, clave incorrecta, rutas maliciosas, versión incompatible, migraciones pendientes, firma incompleta, XML alterado, TrackId ausente, contadores inválidos/antiguos, escritura bloqueada, cambio de credenciales durante la copia, fallo de escritura durante restauración, destino existente y puertos ocupados. Se comprueba que el origen no se modifica y que no se imprime la clave.

La prueba HTTP crea E31/E32 firmados y una recepción pausada, respalda con ambos servidores activos, detiene el origen y arranca exclusivamente la recuperación. Comprueba los mismos XML, hashes y TrackId, descarga PDF, retoma la recepción, reintenta borradores sin duplicarlos y emite los siguientes E31/E32 con el mismo certificado. Todo sucede en instalaciones temporales independientes de los datos habituales.

El registro de cierre está en `output/respaldo/`. La copia de la instalación habitual se guarda bajo `.local/respaldos/`; no se agrega a las evidencias públicas ni al repositorio.

El cierre del 16 de noviembre de 2026 aprobó **318 pruebas en 281,909 segundos**, con 16 pruebas específicas de respaldo y diez escenarios HTTP. La restauración adicional del respaldo habitual recuperó 128 facturas, con las ocho huellas de archivos idénticas al manifiesto; ambos servidores respondieron HTTP 200 y se cerraron al finalizar. Se verificó que las bases originales no cambiaron y se eliminó la recuperación temporal. Esa instalación habitual contiene cero operaciones/recepciones: la recuperación de XML firmados, TrackId y emisiones siguientes se demuestra en el escenario HTTP aislado.

Referencias de implementación: [API de respaldo SQLite](https://www.sqlite.org/backup.html), [Connection.backup de Python](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup).
