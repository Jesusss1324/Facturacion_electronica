# Ejecutable único para Windows

`dist/Facturacion.exe` contiene el intérprete Python, Django, ambos servidores,
los trabajadores, las plantillas, los estilos, los esquemas XSD y las dependencias.
Sólo es necesario entregar ese archivo a un Windows de 64 bits compatible con
Python 3.14. El equipo de destino no necesita instalar Python ni abrir una terminal.

## Uso

1. Copiar `Facturacion.exe` a la ubicación elegida y abrirlo con doble clic.
2. Esperar a que la ventana indique que ambos servicios están disponibles. Se abre
   el navegador en `http://127.0.0.1:8000/acceso/iniciar-sesion/`.
3. En una instalación nueva, configurar el primer administrador y la empresa.
4. Pulsar **Crear certificado local** para generar la clave de desarrollo y registrar
   su certificado público en la entidad. No se sobrescriben certificados existentes.
5. Abrir la entidad desde la ventana, crear su administrador independiente y
   configurar padrón, RNC autorizado y rangos. Configurar las secuencias en facturación.
6. Usar **Cerrar todo** o cerrar la ventana del lanzador para detener ambos servicios.
   Cerrar sólo el navegador mantiene los servicios funcionando.

El `.exe` es un solo archivo para distribuir. PyInstaller extrae recursos a una
carpeta temporal durante la ejecución. Los archivos de negocio son persistentes y
están separados: `%LOCALAPPDATA%\FacturacionElectronica\` contiene
`facturacion.sqlite3`, `entidad.sqlite3`, `django-secret.key`, `entidad-api.key`,
`firma\`, `confianza\` y `logs\`. No borrar esa carpeta al actualizar el programa.
El mismo ejecutable se inicia internamente en dos procesos de servicio; no hay
otros ejecutables del proyecto que deban copiarse junto a él.

La plantilla incluida está vacía: no contiene cuentas, clientes, facturas, material
de firma ni padrón de demostración. No importa automáticamente la instalación de
desarrollo de esta carpeta. Los datos existentes requieren una migración o una
restauración deliberada con las herramientas de respaldo.

Abrir de nuevo el ejecutable reutiliza la instalación que ya está funcionando.
Si los puertos están ocupados por otro programa o por el servidor de desarrollo,
el lanzador informa del conflicto y no termina ni adopta esos servicios.

## Construcción

En PowerShell, desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe -m unittest desktop.tests -v
.\.venv\Scripts\python.exe scripts/build_windows.py
.\.venv\Scripts\python.exe scripts/smoke_windows.py
```

La construcción crea bases nuevas bajo `build/desktop/`, aplica las migraciones y
vacía exclusivamente esas bases temporales mediante el procedimiento existente
de preparación de negocio, con respaldo previo. Después verifica que no queden
registros comerciales, cuentas o secuencias activas, y empaca sólo esas plantillas.
El hook Django propio evita el escaneo automático de `db.*` de PyInstaller.
La especificación rechaza bases o material privado ajenos a la semilla.

Se genera `dist/compilacion.json` con versiones y SHA-256 del ejecutable.
La prueba funcional usa una instalación temporal bajo `tmp/` y escribe su resultado
en `output/windows/prueba-ejecutable.json`. Comprueba dos servicios reales,
autenticación y CSRF, CSS, E31/E32 firmados y validados localmente, XML/PDF/QR,
instancia única, conflicto de puertos, conservación al reiniciar, cierre inesperado
y respaldo cifrado. No usa las bases del negocio.

## Diagnóstico y mantenimiento

La ventana ofrece **Abrir carpeta de datos**. Los archivos `logs/lanzador.log`,
`logs/facturacion.log` y `logs/entidad.log` registran errores; las herramientas
escriben también `logs/herramientas-salida.log`.

Opciones avanzadas, antes de `--manage`:

```powershell
.\Facturacion.exe --data-dir "C:\MiInstalacion" --port 8100 --entity-port 8101
.\Facturacion.exe --data-dir "C:\MiInstalacion" --stop
.\Facturacion.exe --data-dir "C:\MiInstalacion" --manage generar_clave_respaldo --archivo "D:\ClavePrivada.key"
.\Facturacion.exe --data-dir "C:\MiInstalacion" --manage respaldar_instalacion --salida "D:\Copia.ecfbak" --clave-archivo "D:\ClavePrivada.key"
.\Facturacion.exe --data-dir "C:\MiInstalacion" --manage verificar_respaldo --archivo "D:\Copia.ecfbak" --clave-archivo "D:\ClavePrivada.key"
```

Detener la instalación antes de respaldarla. Guardar la clave en un lugar separado.
Las herramientas del ejecutable no solicitan contraseñas mediante una consola;
los respaldos requieren `--clave-archivo`. Los comandos devuelven código de salida
y registran su resultado en los archivos de herramientas.

Para restaurar, ejecutar la herramienta desde la carpeta de origen y elegir un
destino nuevo. Así puede aplicar también su comprobación de retrocesos conocidos:

```powershell
.\Facturacion.exe --data-dir "C:\MiInstalacion" --manage restaurar_instalacion --archivo "D:\Copia.ecfbak" --destino "C:\Recuperada" --clave-archivo "D:\ClavePrivada.key"
.\Facturacion.exe --data-dir "C:\Recuperada"
```

El lanzador comprueba la compatibilidad de la recuperación antes del arranque.
No ejecutar origen y copia recuperada emitiendo al mismo tiempo. El alcance del
control de retrocesos se explica en [respaldo-restauracion.md](respaldo-restauracion.md).

Este paquete conserva el alcance local del proyecto: los certificados y rangos son
de desarrollo y no existe conexión ni aprobación oficial de DGII.
