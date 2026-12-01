"""Prueba real del EXE (o --source), con datos y puertos temporales.

Ejercita ambos servicios, autenticación, E31/E32, firma, PDF/QR, reinicio,
instancia única, puertos ocupados y cierre. Nunca apunta a la instalación real.
"""
from datetime import date, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def wait(condition, message, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = condition()
            if value:
                return value
        except (OSError, ValueError, KeyError, URLError):
            pass
        time.sleep(.2)
    raise AssertionError(message)


def main():
    temporary = ROOT / 'tmp'
    temporary.mkdir(exist_ok=True)
    # Conservar el directorio si falla: logs utilizables para diagnóstico.
    root = Path(tempfile.mkdtemp(prefix='desktop-prueba-', dir=temporary))
    if '--source' in sys.argv:
        command = [sys.executable, str(ROOT / 'launcher.py')]
    elif '--exe' in sys.argv:
        executable = Path(sys.argv[sys.argv.index('--exe') + 1]).resolve()
        if not executable.is_file():
            raise FileNotFoundError(executable)
        command = [str(executable)]
    else:
        independent = root / 'programa independiente'
        independent.mkdir()
        shutil.copyfile(ROOT / 'dist' / 'Facturacion.exe', independent / 'Facturacion.exe')
        command = [str(independent / 'Facturacion.exe')]
    with socket.socket() as a, socket.socket() as b:
        a.bind(('127.0.0.1', 0)); b.bind(('127.0.0.1', 0))
        app_port, entity_port = a.getsockname()[1], b.getsockname()[1]
    common = ['--data-dir', str(root), '--port', str(app_port), '--entity-port', str(entity_port)]
    flags = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    process = None
    checks = []
    def record(label):
        checks.append(label)
        print('OK:', label, flush=True)
    def start():
        nonlocal process
        mode = ['--no-browser'] if '--gui-only' in sys.argv else ['--headless', '--no-browser']
        process = subprocess.Popen(command + common + mode, **flags)
        def ready():
            if process.poll() is not None:
                raise AssertionError(f'El lanzador terminó ({process.returncode}); registros: {root / "logs"}')
            from desktop.supervisor import request
            data = json.loads((root / 'desktop.json').read_text())
            return data if all(request(data[role] + '/_desktop/health')['ejecucion'] == data['ejecucion']
                               for role in ('facturacion', 'entidad')) else None
        return wait(ready, 'No arrancaron ambos servicios.')
    def stop():
        subprocess.run(command + common + ['--stop'], check=True, timeout=30, **flags)
        assert process.wait(timeout=45) == 0
        def ports_closed():
            for port in (app_port, entity_port):
                with socket.socket() as sock:
                    if sock.connect_ex(('127.0.0.1', port)) == 0:
                        return False
            return True
        wait(ports_closed, 'Quedaron servicios después del cierre.', timeout=20)
    try:
        data = start()
        if '--gui-only' in sys.argv:
            record('Ventana de control abierta con ambos servicios disponibles')
            print('Directorio temporal de interfaz:', root, flush=True)
            try:
                assert process.wait(timeout=60) == 0
                wait(lambda: all(socket_closed(p) for p in (app_port, entity_port)),
                     'Quedaron servicios después de cerrar la ventana.', timeout=20)
            except subprocess.TimeoutExpired:
                stop()
            record('Cierre coordinado desde la ventana de control')
            return
        from desktop.bootstrap import configure_environment
        configure_environment(root, app_port, entity_port)
        import django
        django.setup()
        from django.db import connections
        from django.utils import timezone
        from frontend_data.models import (ClienteRegistro, FacturaRegistro, OperacionEmision,
                                          ConfiguracionEmisor, SecuenciaLocal)
        from usuarios.models import Usuario
        from dgii_mock.models import ContribuyenteLocal, RangoLocal, ConfiguracionEntidad
        from frontend_data.e2e_support import Http, Inputs
        assert not ClienteRegistro.objects.exists() and not FacturaRegistro.objects.exists() and not Usuario.objects.exists()
        assert not ContribuyenteLocal.objects.exists()
        record('Instalación nueva sin clientes, facturas, cuentas ni padrón de demostración')
        web = Http(data['facturacion'])
        first_access = web.get('/acceso/iniciar-sesion/')
        assert first_access.status == 302 and first_access.headers['Location'] == '/acceso/configurar/'
        assert web.get('/static/css/global.css').status == 200
        assert web.get('/static/css/pages/configuracion-inicio.css').status == 200
        assert web.get('/static/admin/css/base.css').status == 200
        for path in ('/entidad/','/entidad/configurar/','/entidad/padron/nuevo/','/entidad/rangos/nuevo/'):
            assert Http(data['entidad']).get(path).status == 404
        assert web.post('/_desktop/shutdown', {}, csrf=False).status == 403
        record('Plantillas y CSS completos; administración del mock inaccesible')
        initial_page = web.get('/acceso/configurar/')
        assert initial_page.status == 200 and 'Configuración de inicio'.encode() in initial_page.body
        assert b'Paso 1 de 2' in initial_page.body
        assert web.post('/acceso/configurar/', {'username':'operador-prueba', 'first_name':'Prueba',
            'password1':'Prueba-Ejecutable!2038-segura', 'password2':'Prueba-Ejecutable!2038-segura'}).status == 302
        pending_company = web.get('/inicio/')
        assert pending_company.status == 302 and pending_company.headers['Location'] == '/configuracion/'
        assert web.post('/acceso/cerrar-sesion/',{}).status == 302
        login_page = web.get('/acceso/iniciar-sesion/')
        assert login_page.status == 200 and b'Configurar primer administrador' not in login_page.body
        resumed = web.post('/acceso/iniciar-sesion/', {'username':'operador-prueba','password':'Prueba-Ejecutable!2038-segura'})
        assert resumed.status == 302 and resumed.headers['Location'] == '/configuracion/'
        record('Configuración de inicio automática, primer administrador y reanudación con CSRF real')
        # Configuración real por HTTP: únicamente empresa y clientes de facturación.
        correction = json.loads((ROOT / 'frontend_data/migrations/demo_v2_correcciones.json').read_text())
        rnc = correction['emisor']['nuevo']
        emisor = json.loads((ROOT / 'frontend_data/migrations/emisor_v1.json').read_text(encoding='utf-8'))
        emisor.update(rnc_raw=rnc, rnc=rnc, razon_social='Empresa de prueba del ejecutable', autorizacion='Entorno local de prueba')
        page=web.get('/configuracion/')
        assert page.status==200 and b'Guardar rango' not in page.body and b':8001/entidad/' not in page.body
        assert b'Paso 2 de 2' in page.body
        fields={**emisor,'accion':'emisor','revision':Inputs(page.body).values['revision']}
        completed = web.post('/configuracion/',fields)
        assert completed.status==302 and completed.headers['Location']=='/inicio/'
        assert web.get('/inicio/').status==200
        assert (root/'firma/certificado.pem').is_file() and list((root/'confianza').glob('*.pem'))
        assert all(s.activa for s in SecuenciaLocal.objects.all())
        assert web.post('/configuracion/',{'accion':'31','e31-siguiente':'1'}).status==403
        for i, tipo in enumerate(('RNC', 'CEDULA'), 1):
            ident = correction['clientes'][i-1]['nuevo']
            assert web.get('/clientes/nuevo/').status==200
            assert web.post('/clientes/nuevo/',{'tipo_identificacion':tipo,'identificacion':ident,
                'nombre':f'Cliente de prueba {i}','direccion':'Dirección de prueba'}).status==302
        assert not ContribuyenteLocal.objects.exists() and not RangoLocal.objects.exists()
        connections.close_all()
        record('Guardar empresa prepara firma, confianza y numeración sin configurar el mock')
        invoices = []
        for tipo in ('31', '32'):
            assert web.get('/facturas/nueva/tipo/').status == 200
            response = web.post('/facturas/nueva/tipo/', {'tipo_ecf':tipo})
            assert response.status == 302
            base = response.headers['Location'].removesuffix('cliente/')
            assert web.get(base + 'cliente/').status == 200
            assert web.post(base + 'cliente/', {'cliente_id':'1' if tipo == '31' else '2'}).status == 302
            assert web.get(base + 'datos/').status == 200
            today = datetime.now(ZoneInfo('America/Santo_Domingo')).date().isoformat()
            assert web.post(base + 'datos/', {'fecha_emision':today,'tipo_ingreso':'01','tipo_pago':'contado','forma_pago':'02'}).status == 302
            inputs = Inputs(web.get(base + 'items/?nuevo=1').body).values
            assert web.post(base + 'items/', {'accion':'guardar','revision':inputs['revision'],'tipo':'servicio',
                'concepto':'Servicio del ejecutable & prueba','descripcion':'Documento temporal','unidad':'Servicio',
                'cantidad':'2','precio':'100','descuento':'0'}).status == 302
            assert web.post(base + 'items/', {'accion':'continuar'}).status == 302
            inputs = Inputs(web.get(base + 'totales/').body).values
            assert web.post(base + 'totales/', {'accion':'continuar','huella':inputs['huella']}).status == 302
            inputs = Inputs(web.get(base + 'revision/').body).values
            response = web.post(base + 'emitir/', {'huella':inputs['huella']})
            assert response.status == 302
            pk = int(re.search(r'/facturas/(\d+)/', response.headers['Location'])[1])
            op = wait(lambda: OperacionEmision.objects.filter(factura_id=pk, estado='validado_con_firma').first(),
                      f'E{tipo} no fue firmado y validado. Revisa logs en {root}', timeout=40)
            xml = web.get(f'/facturas/{pk}/xml/descargar/')
            pdf = web.get(f'/facturas/{pk}/pdf/descargar/')
            assert xml.status == 200 and b'Signature' in xml.body
            assert pdf.status == 200 and pdf.body.startswith(b'%PDF-')
            assert web.get(f'/facturas/verificar/{op.id}/{op.xml_sha256}/').status == 200
            invoices.append((pk, op.xml_sha256, op.e_ncf))
            record(f'E{tipo}: emisión HTTP, firma/XSD, validación local, descarga XML/PDF y consulta QR')
        before = (root / 'desktop.json').read_bytes()
        assert subprocess.run(command + common + ['--headless', '--no-browser'], timeout=30, **flags).returncode == 0
        assert (root / 'desktop.json').read_bytes() == before
        record('Segunda apertura reutiliza la instalación sin crear servicios duplicados')
        occupied = root / 'otra-instalacion'
        occupied_command = command + ['--data-dir', str(occupied), '--port', str(app_port),
                                     '--entity-port', str(entity_port), '--headless', '--no-browser']
        assert subprocess.run(occupied_command, timeout=30, **flags).returncode == 1
        assert not (occupied / 'facturacion.sqlite3').exists()
        assert web.get('/inicio/').status == 200
        record('Puerto ocupado: rechaza otra instalación y conserva el servicio existente')
        connections.close_all()
        stop()
        record('Cierre coordinado sin dejar puertos abiertos')
        start()
        assert web.get('/inicio/').status == 200
        for pk, digest, encf in invoices:
            op = OperacionEmision.objects.get(factura_id=pk)
            assert (op.xml_sha256, op.e_ncf)==(digest, encf)
            assert sha256(web.get(f'/facturas/{pk}/xml/descargar/').body).hexdigest() == digest
        assert all(s.siguiente == 2 for s in SecuenciaLocal.objects.all())
        record('Reinicio conserva cuentas, sesión, facturas, XML firmado y secuencias')
        # Terminar únicamente el supervisor de esta ejecución temporal.
        current = json.loads((root / 'desktop.json').read_text())
        os.kill(current['pid'], signal.SIGTERM)
        process.wait(timeout=30)
        wait(lambda: all(socket_closed(port) for port in (app_port, entity_port)),
             'Quedaron servicios huérfanos al terminar el supervisor.', timeout=25)
        record('Cierre inesperado del supervisor también detiene ambos servicios')
        key = root / 'clave-prueba.key'
        for arguments in [
            ['generar_clave_respaldo', '--archivo', str(key)],
            ['respaldar_instalacion', '--salida', str(root / 'prueba.ecfbak'), '--clave-archivo', str(key)],
            ['verificar_respaldo', '--archivo', str(root / 'prueba.ecfbak'), '--clave-archivo', str(key)],
        ]:
            assert subprocess.run(command + common + ['--manage', *arguments], timeout=60, **flags).returncode == 0, arguments[0]
        record('Respaldo cifrado y verificación desde el ejecutable')
        report = {'resultado':'correcto', 'comando':command[0], 'instalacion_temporal':str(root), 'comprobaciones':checks}
        if '--source' not in sys.argv:
            report.update(ejecutable_sha256=sha256(Path(command[0]).read_bytes()).hexdigest(),
                          ejecutable_bytes=Path(command[0]).stat().st_size)
        destination = ROOT / 'output' / 'windows'
        destination.mkdir(parents=True, exist_ok=True)
        report_name = 'prueba-fuente.json' if '--source' in sys.argv else ('prueba-programa-instalado.json' if '--exe' in sys.argv else 'prueba-ejecutable.json')
        (destination / report_name).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Verificación terminada. Instalación de pruebas:',root,flush=True)
    finally:
        if process is not None and process.poll() is None:
            try:
                stop()
            except Exception:
                process.terminate()
                process.wait(timeout=30)


def socket_closed(port):
    with socket.socket() as sock:
        return sock.connect_ex(('127.0.0.1', port)) != 0


if __name__ == '__main__':
    main()
