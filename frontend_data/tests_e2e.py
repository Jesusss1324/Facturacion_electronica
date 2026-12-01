"""Extremo a extremo por HTTP/TCP real, con SQLite y certificados temporales."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo
from uuid import UUID

from django.conf import settings
from django.test import SimpleTestCase

from .e2e_support import Http, Inputs, Instalacion


class FlujoCompletoHTTPTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.install = Instalacion(settings.BASE_DIR)
        cls.addClassCleanup(cls.install.close)
        cls.install.initialize()
        cls.admin = Http(cls.install.entity_url)
        cls.admin.get('/entidad/configurar/')
        response = cls.admin.post('/entidad/configurar/', {
            'usuario': 'administrador-e2e', 'password': 'Pruebas-Locales!2038-seguras',
            'confirmar': 'Pruebas-Locales!2038-seguras'})
        if response.status != 302:
            raise AssertionError('No se pudo configurar el administrador E2E.')

    def setUp(self):
        self.install.relay.arm(None)
        self.install.relay.clear_trace()
        self.web = self.login()
        self.configure()

    def login(self):
        web = Http(self.install.app_url)
        self.assertEqual(web.get('/acceso/iniciar-sesion/').status, 200)
        self.assertEqual(web.post('/acceso/iniciar-sesion/', {'username': 'operador-e2e', 'password': 'Acceso-real-e2e!2038'}).status, 302)
        self.assertEqual(web.get('/inicio/').status, 200)
        return web

    def configure(self, scenario='normal', automatic=True):
        self.assertEqual(self.admin.get('/entidad/').status, 200)
        fields = {'escenario': scenario, 'demora_segundos': '0'}
        if automatic:
            fields['automatico'] = 'on'
        self.assertEqual(self.admin.post('/entidad/', fields).status, 302)

    def new_draft(self, tipo='31', lineas=1):
        self.assertEqual(self.web.get('/facturas/nueva/tipo/').status, 200)
        response = self.web.post('/facturas/nueva/tipo/', {'tipo_ecf': tipo})
        self.assertEqual(response.status, 302)
        path = response.headers['Location']
        match = re.fullmatch(r'/facturas/borradores/([0-9a-f-]+)/cliente/', path)
        self.assertIsNotNone(match)
        base = f'/facturas/borradores/{match[1]}/'
        self.assertEqual(self.web.get(path).status, 200)
        self.assertEqual(self.web.post(path, {'cliente_id': '1' if tipo == '31' else '2'}).headers['Location'], base + 'datos/')
        self.assertEqual(self.web.get(base + 'datos/').status, 200)
        today = datetime.now(ZoneInfo('America/Santo_Domingo')).date().isoformat()
        response = self.web.post(base + 'datos/', {'fecha_emision': today, 'tipo_ingreso': '01',
            'tipo_pago': 'contado', 'forma_pago': '02'})
        self.assertEqual(response.status, 302)
        response = self.web.get(base + 'items/?nuevo=1')
        self.assertEqual(response.status, 200)
        revision = Inputs(response.body).values['revision']
        for i in range(lineas):
            response = self.web.post(base + 'items/', {'accion': 'guardar', 'revision': int(revision) + i,
                'tipo': 'servicio', 'concepto': f'Prueba E2E {i+1:02d} & <integración>', 'descripcion': 'HTTP real',
                'unidad': 'Servicio', 'cantidad': '2.50', 'precio': '123.45', 'descuento': '1.01'})
            self.assertEqual(response.status, 302)
        self.assertEqual(self.web.post(base + 'items/', {'accion': 'continuar'}).headers['Location'], base + 'totales/')
        response = self.web.get(base + 'totales/')
        self.assertEqual(response.status, 200)
        huella = Inputs(response.body).values['huella']
        self.assertEqual(self.web.post(base + 'totales/', {'accion': 'continuar', 'huella': huella}).headers['Location'], base + 'revision/')
        response = self.web.get(base + 'revision/')
        self.assertEqual(response.status, 200)
        huella = Inputs(response.body).values['huella']
        return {'base': base, 'uuid': match[1].replace('-', ''), 'huella': huella, 'tipo': tipo}

    def emit(self, draft, web=None):
        response = (web or self.web).post(draft['base'] + 'emitir/', {'huella': draft['huella']})
        self.assertEqual(response.status, 302)
        location = response.headers['Location']
        match = re.fullmatch(r'/facturas/(\d+)/procesamiento/', location)
        self.assertIsNotNone(match, location)
        return int(match[1])

    def operation(self, pk):
        rows = self.install.rows('facturacion', 'SELECT * FROM frontend_data_operacionemision WHERE factura_id=?', (pk,))
        self.assertEqual(len(rows), 1)
        return rows[0]

    def wait_state(self, pk, state, timeout=20):
        path = f'/facturas/{pk}/operacion/estado/'
        def done():
            response = self.web.get(path)
            self.assertEqual(response.status, 200)
            actual = response.json()['estado']
            if state != 'rechazado':
                self.assertNotIn(actual, ('rechazado', 'conflicto'), self.operation(pk)['resultado_entidad'])
            return actual == state
        self.install.wait(done, timeout=timeout, message=f'Operación {pk} en estado {state}')
        return self.operation(pk)

    def counter(self, tipo):
        return self.install.rows('facturacion', 'SELECT siguiente FROM frontend_data_secuencialocal WHERE tipo_ecf=?', (tipo,))[0]['siguiente']

    def test_users_roles_and_system_configuration_are_enforced_over_http(self):
        admin = self.web
        original = json.loads(self.install.rows('facturacion',
            "SELECT datos FROM frontend_data_configuracionemisor WHERE clave='principal'")[0]['datos'])
        def save_emitter(data):
            page = admin.get('/configuracion/')
            self.assertEqual(page.status, 200)
            revision = Inputs(page.body).values['revision']
            self.assertEqual(admin.post('/configuracion/',{**data,'revision':revision,'accion':'emisor'}).status,302)
        try:
            for username, role in (('consulta-http','receptor'),('emisor-http','emisor')):
                self.assertEqual(admin.get('/acceso/usuarios/nuevo/').status,200)
                self.assertEqual(admin.post('/acceso/usuarios/nuevo/',{'username':username,'rol':role,
                    'password1':'Cuenta-http!83729','password2':'Cuenta-http!83729'}).status,302)
            reader = Http(self.install.app_url)
            reader.get('/acceso/iniciar-sesion/')
            self.assertEqual(reader.post('/acceso/iniciar-sesion/',{'username':'consulta-http',
                'password':'Cuenta-http!83729'}).status,302)
            self.assertEqual(reader.get('/facturas/').status,200)
            before=self.counter('31')
            for path in ('/configuracion/','/acceso/usuarios/','/clientes/nuevo/','/facturas/nueva/tipo/'):
                self.assertEqual(reader.get(path).status,403)
                self.assertEqual(reader.post(path,{}).status,403)
            self.assertEqual(self.counter('31'),before)
            save_emitter({**original,'nombre_comercial':'Empresa configurada por HTTP'})
            self.assertIn(b'Empresa configurada por HTTP',admin.get('/configuracion/').body)
            emitter = Http(self.install.app_url)
            emitter.get('/acceso/iniciar-sesion/')
            self.assertEqual(emitter.post('/acceso/iniciar-sesion/',{'username':'emisor-http',
                'password':'Cuenta-http!83729'}).status,302)
            self.assertEqual(emitter.get('/configuracion/').status,403)
            self.web=emitter
            pk=self.emit(self.new_draft('31'))
            op=self.wait_state(pk,'validado_con_firma')
            snapshot=json.loads(op['instantanea'])
            self.assertEqual(snapshot['emisor']['nombre_comercial'],'Empresa configurada por HTTP')
            self.assertEqual(snapshot['operador']['username'],'emisor-http')
            self.assertEqual(reader.get(f'/facturas/{pk}/xml/descargar/').status,200)
            account=self.install.rows('facturacion',"SELECT id,session_version FROM usuarios_usuario WHERE username='consulta-http'")[0]
            path=f"/acceso/usuarios/{account['id']}/editar/"
            admin.get(path)
            self.assertEqual(admin.post(path,{'rol':'receptor','version':account['session_version']}).status,302)
            self.assertEqual(reader.get('/facturas/').status,302)
            save_emitter(original)
            self.assertEqual(self.operation(pk)['instantanea'],op['instantanea'])
            self.assertEqual(self.operation(pk)['xml'],op['xml'])
        finally:
            self.web=admin
            save_emitter(original)

    def receipt(self, op):
        rows = self.install.rows('entidad', 'SELECT * FROM dgii_mock_recepcionlocal WHERE encf=?', (op['e_ncf'],))
        self.assertEqual(len(rows), 1)
        return rows[0]

    def assert_one_document(self, pk, next_number):
        op = self.operation(pk)
        receipt = self.receipt(op)
        self.assertEqual(receipt['xml'], op['xml'])
        self.assertEqual(receipt['sha256'], op['xml_sha256'])
        self.assertEqual(sha256(op['xml'].encode()).hexdigest(), op['xml_sha256'])
        self.assertEqual(self.counter(op['e_ncf'][1:3]), next_number + 1)
        self.assertEqual(self.install.rows('facturacion', 'SELECT COUNT(*) AS n FROM frontend_data_facturaregistro WHERE borrador_id=?', (op['borrador_id'],))[0]['n'], 1)
        self.assertTrue(json.loads(op['firma']))
        return op, receipt

    def test_normal_e31_e32_forms_signature_views_and_downloads(self):
        for tipo in ('31', '32'):
            with self.subTest(tipo=tipo):
                next_number = self.counter(tipo)
                draft = self.new_draft(tipo, lineas=35 if tipo == '31' else 1)
                pk = self.emit(draft)
                self.wait_state(pk, 'validado_con_firma')
                op, receipt = self.assert_one_document(pk, next_number)
                checks = {c['codigo']: c['estado'] for c in json.loads(receipt['comprobaciones'])}
                self.assertEqual(checks['FIRMA'], 'correcto')
                self.assertEqual(checks['XSD_COMPLETO'], 'correcto')
                self.assertEqual(receipt['estado'], 'validado_con_firma')
                for suffix in ('', 'xml/', 'pdf/', 'procesamiento/'):
                    self.assertEqual(self.web.get(f'/facturas/{pk}/' + suffix).status, 200)
                xml = self.web.get(f'/facturas/{pk}/xml/descargar/')
                self.assertEqual(xml.body, op['xml'].encode())
                pdf = self.web.get(f'/facturas/{pk}/pdf/descargar/')
                self.assertEqual(pdf.headers['Content-Type'], 'application/pdf')
                self.assertTrue(pdf.body.startswith(b'%PDF-'))
                self.assertIn('attachment;', pdf.headers['Content-Disposition'])
                from comprobantes.pdf_testing import leer_qr_pdf
                qr_urls = leer_qr_pdf(pdf.body)
                self.assertEqual(len(qr_urls), 1)
                self.assertTrue(qr_urls[0].startswith(self.install.app_url + '/facturas/verificar/'))
                from urllib.parse import urlsplit
                consultation = Http(self.install.app_url).get(urlsplit(qr_urls[0]).path)
                self.assertEqual(consultation.status, 200)
                self.assertIn(op['xml_sha256'].encode(), consultation.body)
                from io import BytesIO
                from pypdf import PdfReader
                pages = len(PdfReader(BytesIO(pdf.body)).pages)
                self.assertGreater(pages, 1 if tipo == '31' else 0)
                if os.environ.get('E2E_EVIDENCE_DIR'):
                    directory = Path(os.environ['E2E_EVIDENCE_DIR']).resolve()
                    directory.relative_to((Path(settings.BASE_DIR) / 'output').resolve())
                    directory.mkdir(parents=True, exist_ok=True)
                    (directory / f'evidencia-e{tipo}-qr.pdf').write_bytes(pdf.body)
                    (directory / f'evidencia-e{tipo}-firmado.xml').write_bytes(xml.body)
                    (directory / f'evidencia-e{tipo}-qr.json').write_text(json.dumps({
                        'generado_utc':datetime.now(ZoneInfo('UTC')).isoformat(),
                        'operacion_id':str(UUID(op['id'])), 'track_id':str(UUID(receipt['track_id'])),
                        'estado_entidad':receipt['estado'], 'firma':json.loads(op['firma']),
                        'tipo': tipo, 'encf': op['e_ncf'], 'xml_sha256': op['xml_sha256'],
                        'pdf_sha256': sha256(pdf.body).hexdigest(), 'paginas_pdf': pages,
                        'qr_url': qr_urls[0], 'consulta_http': consultation.status,
                        'comprobaciones': json.loads(receipt['comprobaciones']),
                        'nota': 'Instalación temporal de prueba; la URL deja de estar disponible al finalizar la suite.'
                    }, ensure_ascii=False, indent=2), encoding='utf-8')
                result = self.web.get(f'/facturas/{pk}/resultado/')
                self.assertEqual(result.headers['Location'], f'/facturas/{pk}/procesamiento/')
                track = str(UUID(receipt['track_id']))
                self.assertEqual(self.admin.get(f'/entidad/recepciones/{track}/').status, 200)
                # El borrador emitido queda bloqueado incluso por HTTP.
                edit = self.web.post(draft['base'] + 'datos/', {'tipo_pago': 'gratuito'})
                self.assertEqual(edit.headers['Location'], f'/facturas/{pk}/')

    def test_lost_response_recovers_track_without_resending(self):
        self.configure('respuesta_perdida')
        next_number = self.counter('31')
        pk = self.emit(self.new_draft())
        self.wait_state(pk, 'validado_con_firma')
        op, receipt = self.assert_one_document(pk, next_number)
        trace = self.install.relay.trace(op['e_ncf'])
        self.assertEqual([r['status'] for r in trace if r['method'] == 'POST'], [504])
        self.assertTrue(any(r['method'] == 'GET' and r['status'] == 200 for r in trace))
        self.assertEqual(json.loads(op['resultado_entidad'])['trackId'].replace('-', ''), receipt['track_id'])

    def test_connection_cut_before_receipt_requires_404_before_retry_same_bytes(self):
        self.install.relay.arm('drop_before')
        next_number = self.counter('31')
        pk = self.emit(self.new_draft())
        self.wait_state(pk, 'validado_con_firma')
        op, _ = self.assert_one_document(pk, next_number)
        trace = self.install.relay.trace(op['e_ncf'])
        posts = [r for r in trace if r['method'] == 'POST']
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[0]['fault'], 'drop_before')
        self.assertEqual(posts[0]['body'], posts[1]['body'])
        self.assertTrue(any(r['method'] == 'GET' and r['status'] == 404
                            for r in trace[trace.index(posts[0])+1:trace.index(posts[1])]))

    def test_backup_restore_starts_recovered_installation_preserves_documents_and_emits_next_numbers(self):
        import subprocess
        import sys
        from frontend_data.backup import restored_environment
        original_root, original_env = self.install.root, dict(self.install.env)
        key = original_root/'recuperacion.key'
        archive = original_root/'prueba.ecfbak'
        target = original_root/'recuperada'
        def command(*args):
            response = subprocess.run([sys.executable, str(self.install.base/'manage.py'), *args],
                cwd=self.install.base, env=original_env, capture_output=True, text=True, encoding='utf-8', timeout=60,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            self.assertEqual(response.returncode,0,response.stderr)
        validated = []
        for tipo in ('31','32'):
            draft = self.new_draft(tipo)
            pk = self.emit(draft)
            op = self.wait_state(pk,'validado_con_firma')
            validated.append((draft,pk,op))
        self.configure(automatic=False)
        pending_pk = self.emit(self.new_draft('31'))
        pending_op = self.wait_state(pending_pk,'recibido')
        self.assertEqual(json.loads(pending_op['instantanea'])['operador']['username'],'operador-e2e')
        pending_track = self.receipt(pending_op)['track_id']
        counters = {tipo:self.counter(tipo) for tipo in ('31','32')}
        try:
            command('generar_clave_respaldo','--archivo',str(key))
            command('respaldar_instalacion','--salida',str(archive),'--clave-archivo',str(key))
            command('verificar_respaldo','--archivo',str(archive),'--clave-archivo',str(key))
            self.install.stop('facturacion')
            self.install.stop('entidad')
            command('restaurar_instalacion','--archivo',str(archive),'--destino',str(target),'--clave-archivo',str(key))
            self.assertEqual((target/'entidad-api.key').read_bytes(),(original_root/'api.key').read_bytes())
            self.install.root = target
            self.install.env = {**original_env,**restored_environment(target,self.install.app_port,self.install.entity_port),
                                'LOCAL_ENTITY_URL':self.install.relay.url}
            self.install.start('entidad')
            self.install.start('facturacion')
            self.web = self.login()
            self.assertEqual({tipo:self.counter(tipo) for tipo in counters},counters)
            self.assertEqual(self.receipt(pending_op)['track_id'],pending_track)
            self.assertEqual(self.receipt(pending_op)['estado'],'recibido')
            self.configure()
            self.wait_state(pending_pk,'validado_con_firma',timeout=45)
            for draft,pk,old in validated:
                recovered = self.operation(pk)
                self.assertEqual(recovered['xml'],old['xml'])
                self.assertEqual(recovered['xml_sha256'],old['xml_sha256'])
                self.assertEqual(recovered['resultado_entidad'],old['resultado_entidad'])
                self.assertEqual(self.web.get(f'/facturas/{pk}/xml/descargar/').body,old['xml'].encode())
                pdf = self.web.get(f'/facturas/{pk}/pdf/descargar/')
                self.assertTrue(pdf.body.startswith(b'%PDF-'))
                self.assertEqual(self.emit(draft),pk)
                self.assertEqual(self.counter(draft['tipo']),counters[draft['tipo']])
            for tipo in ('31','32'):
                next_pk = self.emit(self.new_draft(tipo))
                next_op = self.wait_state(next_pk,'validado_con_firma')
                self.assertEqual(next_op['e_ncf'],f'E{tipo}{counters[tipo]:010d}')
                self.assertEqual(self.counter(tipo),counters[tipo]+1)
                self.assertEqual(json.loads(next_op['firma'])['sha256_certificado'],json.loads(validated[0][2]['firma'])['sha256_certificado'])
        finally:
            self.install.stop('facturacion')
            self.install.stop('entidad')
            self.install.root, self.install.env = original_root, original_env
            self.install.start('entidad')
            self.install.start('facturacion')
            self.web = self.login()
            self.configure()
            self.wait_state(pending_pk,'validado_con_firma',timeout=45)

    def test_unavailable_entity_waits_for_confirmed_nonreceipt(self):
        self.configure('indisponible')
        next_number = self.counter('31')
        pk = self.emit(self.new_draft())
        op = self.wait_state(pk, 'consultar')
        self.install.wait(lambda: any(r['method'] == 'GET' and r['status'] == 503
                                     for r in self.install.relay.trace(op['e_ncf'])))
        trace = self.install.relay.trace(op['e_ncf'])
        self.assertEqual(len([r for r in trace if r['method'] == 'POST']), 1)
        self.assertFalse(self.install.rows('entidad', 'SELECT track_id FROM dgii_mock_recepcionlocal WHERE encf=?', (op['e_ncf'],)))
        self.configure()
        self.wait_state(pk, 'validado_con_firma')
        self.assert_one_document(pk, next_number)
        trace = self.install.relay.trace(op['e_ncf'])
        posts = [r for r in trace if r['method'] == 'POST']
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[0]['body'], posts[1]['body'])
        self.assertTrue(any(r['method'] == 'GET' and r['status'] == 404 for r in trace[:trace.index(posts[1])]))

    def test_process_killed_after_receipt_recovers_without_stealing_live_lease(self):
        self.install.relay.arm('hold_after')
        next_number = self.counter('31')
        draft = self.new_draft()
        pk = self.emit(draft)
        self.assertTrue(self.install.relay.received.wait(10), self.install.diagnostics())
        op = self.operation(pk)
        self.assertEqual(op['estado'], 'enviando')
        receipt = self.receipt(op)
        self.install.stop('facturacion', hard=True)
        self.install.relay.release.set()
        self.install.start('facturacion')
        # El bloqueo dura 30 s reales. No se manipula SQLite para adelantarlo.
        self.assertEqual(self.operation(pk)['bloqueo_token'], op['bloqueo_token'])
        self.assertEqual(self.operation(pk)['estado'], 'enviando')
        self.assertEqual(self.emit(draft), pk)
        self.wait_state(pk, 'validado_con_firma', timeout=40)
        recovered, same_receipt = self.assert_one_document(pk, next_number)
        self.assertEqual(same_receipt['track_id'], receipt['track_id'])
        self.assertEqual(recovered['xml'], op['xml'])
        self.assertEqual(len([r for r in self.install.relay.trace(op['e_ncf']) if r['method'] == 'POST']), 1)

    def test_entity_restart_preserves_paused_receipt_and_resumes_worker(self):
        self.configure(automatic=False)
        next_number = self.counter('32')
        pk = self.emit(self.new_draft('32'))
        op = self.wait_state(pk, 'recibido')
        receipt = self.receipt(op)
        self.install.stop('entidad', hard=True)
        self.install.start('entidad')
        self.assertEqual(self.receipt(op)['track_id'], receipt['track_id'])
        self.assertEqual(self.receipt(op)['estado'], 'recibido')
        self.configure()
        self.wait_state(pk, 'validado_con_firma')
        self.assert_one_document(pk, next_number)

    def test_parallel_emit_http_requests_share_one_reservation(self):
        next_number = self.counter('31')
        draft = self.new_draft()
        clients = [self.login() for _ in range(4)]
        with ThreadPoolExecutor(max_workers=4) as executor:
            ids = list(executor.map(lambda web: self.emit(draft, web), clients))
        self.assertEqual(len(set(ids)), 1)
        self.wait_state(ids[0], 'validado_con_firma')
        self.assert_one_document(ids[0], next_number)

    def test_historical_search_and_csv_preserve_snapshot_after_customer_edit(self):
        import csv
        from io import StringIO
        from urllib.parse import urlencode
        pk = self.emit(self.new_draft())
        op = self.wait_state(pk, 'validado_con_firma')
        cliente = self.install.rows('facturacion', 'SELECT * FROM frontend_data_clienteregistro WHERE id=1')[0]
        fields = {k: cliente[k] for k in ('nombre', 'identificacion', 'telefono', 'email', 'direccion')}
        fields.update(tipo_identificacion='RNC', activo='1')
        self.assertEqual(self.web.get('/clientes/1/editar/').status, 200)
        try:
            response = self.web.post('/clientes/1/editar/', {**fields, 'nombre': 'Nombre posterior E2E & edición'})
            self.assertEqual(response.status, 302)
            # Seguir la redirección consume el aviso de edición, como hace el navegador.
            self.assertEqual(self.web.get(response.headers['Location']).status, 200)
            history = self.web.get('/facturas/?' + urlencode({'q': op['e_ncf'], 'origen': 'local'}))
            self.assertEqual(history.status, 200)
            self.assertIn(cliente['nombre'], history.body.decode())
            self.assertNotIn('Nombre posterior E2E', history.body.decode())
            exported = self.web.get('/facturas/?' + urlencode({'q': op['e_ncf'], 'origen': 'local', 'export': 'csv'}))
            rows = list(csv.DictReader(StringIO(exported.body.decode('utf-8-sig'))))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['Razón Social Receptor'], cliente['nombre'])
            self.assertEqual(rows[0]['Origen'], 'Emisión local')
            self.assertEqual(rows[0]['Fuente de datos'], 'Instantánea de emisión')
            self.assertEqual(rows[0]['TrackId almacenado'], json.loads(op['resultado_entidad'])['trackId'])
            self.assertEqual(self.web.get(f'/facturas/{pk}/resultado/').headers['Location'], f'/facturas/{pk}/procesamiento/')
        finally:
            self.assertEqual(self.web.post('/clientes/1/editar/', fields).status, 302)

    def test_real_auth_csrf_stale_totals_and_untrusted_signature_are_rejected(self):
        next_number = self.counter('31')
        draft = self.new_draft()
        self.assertEqual(Http(self.install.app_url).get('/facturas/').status, 302)
        self.assertEqual(self.web.post(draft['base'] + 'emitir/', {'huella': draft['huella']}, csrf=False).status, 403)
        bad = self.web.post(draft['base'] + 'emitir/', {'huella': 'huella-obsoleta'})
        self.assertEqual(bad.headers['Location'], draft['base'] + 'revision/')
        self.assertEqual(self.counter('31'), next_number)
        trust = list((self.install.root / 'confianza').glob('*.pem'))
        self.assertEqual(len(trust), 1)
        public = trust[0].read_bytes()
        trust[0].unlink()
        try:
            pk = self.emit(draft)
            op = self.wait_state(pk, 'rechazado')
            self.assert_one_document(pk, next_number)
            checks = json.loads(self.receipt(op)['comprobaciones'])
            self.assertEqual(next(c['estado'] for c in checks if c['codigo'] == 'FIRMA'), 'error')
            detail = self.web.get(f'/facturas/{pk}/').body.decode()
            self.assertIn('RECHAZO DE LA ENTIDAD LOCAL', detail)
            self.assertIn('Certificado no registrado', detail)
            self.assertNotIn('APROBADO DGII', detail)
        finally:
            trust[0].write_bytes(public)
