"""El usuario configura su empresa; el mock permanece cerrado y determinista."""
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import tempfile
from uuid import uuid4

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from usuarios.models import Usuario
from frontend_data.models import ConfiguracionEmisor, SecuenciaLocal
from frontend_data.installation import prepare_company
from frontend_data.sqlite_repository import SQLiteRepository


@override_settings(LOCAL_ENTITY_MANAGED=True,LOCAL_ENTITY_ADMIN_ENABLED=False)
class ManagedMockTests(TestCase):
    databases={'default','entidad'}

    def setUp(self):
        super().setUp()
        temporary=Path(settings.BASE_DIR)/'tmp'
        temporary.mkdir(exist_ok=True)
        self.directory=tempfile.TemporaryDirectory(dir=temporary)
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)
        self.override=override_settings(LOCAL_XML_SIGNING_DIR=self.root/'firma',LOCAL_XML_TRUST_DIR=self.root/'confianza')
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.user=Usuario.objects.create_user('admin-mock',password='Empresa-prueba!2038',rol='admin')
        self.client.force_login(self.user)
        self.config=ConfiguracionEmisor.objects.get(pk='principal')

    def save_company(self):
        from .configuration import revision
        data={**self.config.datos,'accion':'emisor','revision':revision(self.config.datos)}
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post('/configuracion/',data)

    def test_save_company_prepares_signature_and_sequences_without_changing_authority_records(self):
        from dgii_mock.models import ContribuyenteLocal,RangoLocal,ConfiguracionEntidad
        before=(list(ContribuyenteLocal.objects.values()),list(RangoLocal.objects.values()),list(ConfiguracionEntidad.objects.values()))
        numbers=dict(SecuenciaLocal.objects.values_list('tipo_ecf','siguiente'))
        SecuenciaLocal.objects.update(activa=False)
        self.assertEqual(self.save_company().status_code,302)
        self.assertTrue((self.root/'firma/certificado.pem').is_file())
        self.assertEqual(len(list((self.root/'confianza').glob('*.pem'))),1)
        self.assertTrue(all(s.activa and s.siguiente>=numbers[s.tipo_ecf] for s in SecuenciaLocal.objects.all()))
        self.assertEqual(before,(list(ContribuyenteLocal.objects.values()),list(RangoLocal.objects.values()),list(ConfiguracionEntidad.objects.values())))
        certificate=(self.root/'firma/certificado.pem').read_bytes()
        counters=dict(SecuenciaLocal.objects.values_list('tipo_ecf','siguiente'))
        self.assertEqual(self.save_company().status_code,302)
        self.assertEqual(certificate,(self.root/'firma/certificado.pem').read_bytes())
        self.assertEqual(counters,dict(SecuenciaLocal.objects.values_list('tipo_ecf','siguiente')))

    def test_company_page_has_no_authority_link_or_range_controls(self):
        response=self.client.get('/configuracion/')
        self.assertContains(response,'Datos de tu empresa')
        self.assertNotContains(response,'Abrir panel de la entidad')
        self.assertNotContains(response,'Guardar rango')
        self.assertNotContains(response,':8001/entidad/')
        self.assertEqual(self.client.post('/configuracion/',{'accion':'31','e31-siguiente':1}).status_code,403)

    @override_settings(ROOT_URLCONF='dgii_mock.urls')
    def test_authority_admin_routes_are_unavailable_even_to_billing_admin(self):
        from dgii_mock.models import AdministradorEntidad
        count=AdministradorEntidad.objects.count()
        for path in ['/entidad/','/entidad/configurar/','/entidad/login/','/entidad/padron/nuevo/','/entidad/rangos/nuevo/']:
            self.assertEqual(self.client.get(path).status_code,404,path)
            self.assertEqual(self.client.post(path,{}).status_code,404,path)
        self.assertEqual(AdministradorEntidad.objects.count(),count)

    def test_fixed_policy_ignores_mutable_diagnostic_configuration(self):
        from dgii_mock.models import ConfiguracionEntidad
        from dgii_mock.preset import policy,party_allowed
        ConfiguracionEntidad.objects.update(automatico=False,escenario='indisponible',rnc_autorizado='')
        self.assertTrue(policy().automatico)
        self.assertEqual(policy().escenario,'normal')
        self.assertTrue(party_allowed('103000012',credit=True))
        self.assertFalse(party_allowed('103000037'))
        self.assertFalse(party_allowed('00123450041',credit=True))
        self.assertFalse(party_allowed('123'))

    def test_signed_documents_validate_without_user_managed_padron_or_ranges(self):
        from frontend_data.configuration import get_emisor_info
        from frontend_data.entities import LineaFactura
        from comprobantes.items import resumen_lineas
        from comprobantes.xml_document import construir_documento
        from comprobantes.signature import firmar_xml
        from dgii_mock.validation import analizar,validar
        from dgii_mock.models import ContribuyenteLocal,RangoLocal
        prepare_company()
        ContribuyenteLocal.objects.update(activo=False)
        RangoLocal.objects.update(activo=False)
        repo=SQLiteRepository()
        line=LineaFactura(uuid4(),'servicio','Servicio de prueba','','Servicio',Decimal('1'),Decimal('100'),Decimal('0'))
        for kind in ('31','32'):
            invoice=replace(repo.get_factura(1),tipo_ecf=kind,e_ncf=f'E{kind}0000000900',lineas=(line,),
                fecha_emision=timezone.now(),fecha_vencimiento=None,vencimiento_secuencia='31/12/2028')
            raw=construir_documento(invoice,repo.get_cliente(1 if kind=='31' else 2),get_emisor_info(),(line,),resumen_lineas((line,)),invoice.e_ncf)
            signed,_=firmar_xml(raw)
            checks=validar(analizar(signed.encode()))
            self.assertFalse([c for c in checks if c['estado']=='error'],checks)

    def test_partial_signing_material_is_never_overwritten(self):
        path=self.root/'firma/clave.pem'
        path.parent.mkdir()
        path.write_bytes(b'conservar-material')
        with self.assertRaises(ValueError):
            prepare_company()
        self.assertEqual(path.read_bytes(),b'conservar-material')

    def test_missing_company_redirects_emission_to_setup(self):
        self.config.datos={}
        self.config.save()
        self.assertEqual(self.client.get('/facturas/nueva/tipo/')['Location'],'/configuracion/')
