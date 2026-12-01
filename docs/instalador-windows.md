# Instalador de Windows

El archivo para entregar es `dist/InstalarFacturacion.exe`. Incluye el programa
completo, sin descargas adicionales durante la instalación y sin requerir Python.
El asistente está en español y se instala para el usuario actual.

## Instalar y usar

1. Abrir `InstalarFacturacion.exe` y seguir el asistente.
2. Elegir la carpeta del programa, o conservar la ubicación predeterminada:
   `%LOCALAPPDATA%\Programs\FacturacionElectronica`.
3. Al terminar quedan accesos directos de **Facturación Electrónica** en el escritorio
   y el menú Inicio. El asistente permite abrir el programa al finalizar.
4. El programa arranca facturación, la entidad local y sus trabajadores; abre el
   navegador cuando ambos servicios están disponibles.
5. Si la carpeta de datos es nueva, se abre **Configuración de inicio**: crear el
   administrador y completar la empresa. Al finalizar se abre el inicio del sistema.
   Si se interrumpe el segundo paso, se retoma al iniciar sesión. El resto de la
   preparación es automática, según la [guía del ejecutable](ejecutable-windows.md).

La instalación mantiene las funciones existentes: clientes, borradores y E31/E32,
usuarios y permisos, configuración, bitácora, firma local, XML, PDF, QR, entidad
local y herramientas de respaldo. No cambia el alcance fiscal del proyecto:
continúa siendo un entorno local de pruebas sin conexión oficial con DGII.

## Datos, actualizaciones y desinstalación

Los datos se guardan por separado en `%LOCALAPPDATA%\FacturacionElectronica`.
Ahí permanecen las dos bases, usuarios, documentos, contadores, claves y certificados.
El instalador no sobrescribe ni importa bases de trabajo o de demostración.

Para actualizar, pulsar **Cerrar todo** en la ventana del programa y ejecutar el
instalador nuevo. La identidad de instalación es estable, de modo que las versiones
nuevas actualizan la misma aplicación. El instalador y desinstalador detectan el
programa abierto mediante un mutex de Windows y piden cerrarlo antes de continuar.
No terminan sus procesos por la fuerza.

Para desinstalar, usar Configuración de Windows > Aplicaciones > Facturación
Electrónica. Se retiran el programa, la guía y los accesos directos. La carpeta de
datos y los respaldos se conservan. Una reinstalación vuelve a usar esos datos.
Mantener, además, respaldos cifrados en un medio independiente.

## Construcción reproducible

Desde la raíz del proyecto, en PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe -m unittest desktop.tests -v
.\.venv\Scripts\python.exe scripts/build_windows.py
.\scripts\prepare_installer_tools.ps1
.\.venv\Scripts\python.exe scripts/build_installer.py --version 1.2.0
```

`prepare_installer_tools.ps1` descarga Inno Setup 7.1.1 desde su publicación oficial,
comprueba SHA-256 y firma Authenticode, y lo prepara en modo portable bajo
`build/installer-tools/`. No agrega asociaciones ni accesos directos del compilador.
También se puede definir `INNO_ISCC` apuntando a un compilador Inno Setup 7 instalado.

`packaging/installer/Facturacion.iss` define el asistente, las rutas, los accesos y la
conservación de datos. `build_installer.py` comprueba la huella del ejecutable antes
de empacarlo. Los archivos `dist/compilacion.json` y `dist/instalador.json` registran
versiones y huellas de los artefactos; no es necesario entregarlos para instalar.

## Comprobación

```powershell
.\.venv\Scripts\python.exe scripts/smoke_installer.py
```

La prueba compila la misma especificación con un AppId y accesos directos exclusivos
de prueba. Instala en una carpeta temporal bajo `tmp/`; comprueba el destino y la
carpeta de trabajo de ambos accesos; ejecuta el recorrido funcional del programa
instalado; verifica que no se pueda actualizar con el programa abierto; y comprueba
actualización, desinstalación y reinstalación con conservación de bases y certificados.
Retira su registro y accesos de prueba al terminar. No sustituye una instalación
habitual ni utiliza las bases de desarrollo.

Las evidencias quedan en `output/windows/prueba-instalador.json` y
`output/windows/prueba-programa-instalado.json`. Los registros detallados de Setup
se conservan en la carpeta temporal de prueba para diagnóstico.
