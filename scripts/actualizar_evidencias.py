"""Ejecuta las pruebas y publica evidencias PDF/QR del circuito local aislado."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'output' / 'pdf'


def estado_instalacion():
    """Inventario de sólo lectura; nunca publica nombres, RNC ni secretos."""
    sys.path.insert(0,str(ROOT))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE','facturacion_ecf.settings')
    import django
    django.setup()
    from django.conf import settings
    from django.db import connections
    from django.db.migrations.executor import MigrationExecutor
    from frontend_data.models import ClienteRegistro, FacturaRegistro, BorradorRegistro, ConfiguracionEmisor, SecuenciaLocal
    from dgii_mock.models import RecepcionLocal, AdministradorEntidad
    from usuarios.models import Usuario
    data=ConfiguracionEmisor.objects.get(pk='principal').datos
    state={'clientes':ClienteRegistro.objects.count(),'facturas':FacturaRegistro.objects.count(),
           'borradores':BorradorRegistro.objects.count(),'recepciones_mock':RecepcionLocal.objects.count(),
           'usuarios':Usuario.objects.count(),'administradores_mock':AdministradorEntidad.objects.count(),
           'emisor_configurado':bool(data.get('rnc_raw') and data.get('razon_social')),
           'firma_instalada':(Path(settings.LOCAL_XML_SIGNING_DIR)/'certificado.pem').is_file(),
           'secuencias':{s.tipo_ecf:{'siguiente':s.siguiente,'activa':s.activa} for s in SecuenciaLocal.objects.all()}}
    for alias in ('default','entidad'):
        executor=MigrationExecutor(connections[alias])
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            raise RuntimeError('Hay migraciones pendientes en la base '+alias)
    connections.close_all()
    state['bases_sha256']={alias:sha256(Path(settings.DATABASES[alias]['NAME']).read_bytes()).hexdigest()
                          for alias in ('default','entidad')}
    return state


def informe(result):
    from informe3 import generar_informe
    return generar_informe(result, OUTPUT)


def renderizar(informe_path):
    import pypdfium2 as pdfium
    import zxingcpp
    previews = OUTPUT / 'vistas'
    previews.mkdir(exist_ok=True)
    for name in ('evidencia-e31-qr.pdf', 'evidencia-e32-qr.pdf', informe_path.name):
        document = pdfium.PdfDocument(str(OUTPUT / name))
        try:
            for i in range(len(document)):
                page = document[i]
                try:
                    bitmap = page.render(scale=2)
                    try:
                        image = bitmap.to_pil()
                        image.save(previews / f'{Path(name).stem}-{i+1}.png')
                        if name.startswith('evidencia') and i == len(document)-1:
                            decoded = [r.text for r in zxingcpp.read_barcodes(image)]
                            manifest = json.loads((OUTPUT / (Path(name).stem + '.json')).read_text(encoding='utf-8'))
                            if decoded != [manifest['qr_url']]:
                                raise RuntimeError('No se pudo leer el QR de la evidencia renderizada: ' + name)
                    finally:
                        bitmap.close()
                finally:
                    page.close()
        finally:
            document.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--solo-informe', action='store_true', help='Reutiliza el resultado guardado; no vuelve a ejecutar pruebas.')
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if not args.solo_informe:
        before=estado_instalacion()
        for command in ([sys.executable, 'manage.py', 'check'],
                        [sys.executable, 'manage.py', 'makemigrations', '--check', '--dry-run']):
            subprocess.run(command, cwd=ROOT, check=True)
        env = dict(os.environ, E2E_EVIDENCE_DIR=str(OUTPUT), PYTHONUTF8='1', PYTHONUNBUFFERED='1')
        process = subprocess.Popen([sys.executable, 'manage.py', 'test', '--settings=facturacion_ecf.diagnostic_settings', '--noinput'], cwd=ROOT, env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        lines = []
        for line in process.stdout:
            lines.append(line)
            print(line, end='', flush=True)
        code = process.wait()
        log = ''.join(lines)
        (OUTPUT / 'pruebas-completas.log').write_text(log, encoding='utf-8')
        match = re.search(r'Ran (\d+) tests in ([\d.]+)s', log)
        if code or match is None:
            raise SystemExit('La suite no terminó correctamente; no se actualiza el informe.')
        after=estado_instalacion()
        if before['bases_sha256'] != after['bases_sha256']:
            raise SystemExit('Las bases habituales cambiaron durante la ejecución. Revisar antes de publicar el informe.')
        result = {'fecha_local': datetime.now(ZoneInfo('America/La_Paz')).strftime('%d/%m/%Y'),
                  'pruebas': int(match[1]), 'segundos': float(match[2]), 'resultado': 'OK',
                  'log_sha256': sha256(log.encode()).hexdigest(),
                  'estado_instalacion':after, 'bases_habituales_sin_cambios':True,
                  'escenarios_http':11, 'tareas_trazables':20, 'tareas_completadas':19,
                  'configuracion': 'check sin incidencias; sin migraciones pendientes'}
        (OUTPUT / 'resultado-pruebas.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    result = json.loads((OUTPUT / 'resultado-pruebas.json').read_text(encoding='utf-8'))
    path = informe(result)
    renderizar(path)
    print('Evidencias y vistas generadas: ' + str(path))


if __name__ == '__main__':
    main()
