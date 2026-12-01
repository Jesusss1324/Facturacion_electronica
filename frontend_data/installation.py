"""Preparación automática del emisor, sin administración del mock por el usuario."""
from datetime import date
import logging
from pathlib import Path
import re
from threading import RLock
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from django.conf import settings
from django.db import transaction
from django.db.models import Max

_lock = RLock()


def company_configured(data=None):
    if data is None:
        from .models import ConfiguracionEmisor
        data = ConfiguracionEmisor.objects.get(pk='principal').datos
    return all(str(data.get(key, '')).strip() for key in ('rnc_raw','razon_social','direccion'))


def company_setup_required(data=None):
    if data is None:
        from .models import ConfiguracionEmisor
        data = ConfiguracionEmisor.objects.get(pk='principal').datos
    return not company_configured(data) or bool(data.get('_configuracion_inicio_pendiente'))


def prepare_company():
    if not getattr(settings,'LOCAL_ENTITY_MANAGED',True):
        return False
    from .models import ConfiguracionEmisor, SecuenciaLocal, FacturaRegistro, OperacionEmision
    from comprobantes.certificates import crear_certificado, confiar_certificado
    from comprobantes.signature import comprobar_certificado
    from dgii_mock.preset import profile
    with _lock:
        data=ConfiguracionEmisor.objects.get(pk='principal').datos
        if not company_configured(data):
            return False
        directory=Path(settings.LOCAL_XML_SIGNING_DIR)
        paths=[directory/name for name in ('certificado.pem','clave.pem','clave.password')]
        if not any(p.exists() for p in paths):
            crear_certificado(data['rnc_raw'])
        if not all(p.is_file() for p in paths):
            raise ValueError('La preparación de firma está incompleta; los archivos existentes se conservan.')
        public=paths[0].read_bytes()
        certificate=x509.load_pem_x509_certificate(public)
        comprobar_certificado(certificate,data['rnc_raw'])
        trusted=Path(settings.LOCAL_XML_TRUST_DIR)/(data['rnc_raw']+'-'+certificate.fingerprint(hashes.SHA256()).hex()+'.pem')
        if not trusted.is_file() or trusted.read_bytes()!=public:
            confiar_certificado(public,data['rnc_raw'])
        preset=profile()
        with transaction.atomic():
            for kind in preset['tipos']:
                seq,_=SecuenciaLocal.objects.select_for_update().get_or_create(tipo_ecf=kind,defaults={'siguiente':1})
                before=(seq.siguiente,seq.limite,seq.activa,seq.vencimiento)
                used=OperacionEmision.objects.filter(secuencia=seq).aggregate(value=Max('numero'))['value'] or 0
                for encf in FacturaRegistro.objects.filter(tipo_ecf=kind).values_list('e_ncf',flat=True):
                    if re.fullmatch('E'+kind+r'[0-9]{10}',encf):
                        used=max(used,int(encf[3:]))
                seq.siguiente=max(seq.siguiente,used+1)
                seq.limite=preset['secuencia_hasta']
                seq.activa=seq.siguiente<=seq.limite
                if seq.vencimiento is None or seq.vencimiento<date.today():
                    seq.vencimiento=date.fromisoformat(preset['vencimiento'])
                if before!=(seq.siguiente,seq.limite,seq.activa,seq.vencimiento):
                    seq.save()
        return True


def prepare_existing_company():
    try:
        return prepare_company()
    except (OSError, ValueError):
        logging.getLogger(__name__).exception('No se completó la preparación automática de la empresa.')
        return False
