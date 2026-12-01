"""Administración de la única empresa y sus contadores locales."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import logging
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from comprobantes.signature import comprobar_certificado
from frontend_data.models import ConfiguracionEmisor, SecuenciaLocal
from frontend_data.installation import company_configured, company_setup_required
from usuarios.audit import registrar


class EmisorForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput)
    rnc_raw = forms.CharField(label='RNC / cédula del emisor', max_length=20)
    razon_social = forms.CharField(label='Razón social', max_length=150)
    nombre_comercial = forms.CharField(label='Nombre comercial', max_length=150, required=False)
    direccion = forms.CharField(label='Dirección', max_length=100)
    direccion_linea2 = forms.CharField(label='Dirección adicional', max_length=150, required=False)
    telefono = forms.CharField(label='Teléfono', max_length=30, required=False)
    email = forms.EmailField(label='Correo electrónico', required=False)
    actividad = forms.CharField(label='Actividad', max_length=200, required=False)
    sucursal = forms.CharField(label='Sucursal', max_length=100, required=False)
    municipio = forms.CharField(label='Municipio', max_length=100, required=False)
    provincia = forms.CharField(label='Provincia', max_length=100, required=False)

    def clean_rnc_raw(self):
        raw = self.cleaned_data['rnc_raw']
        if not re.fullmatch(r'[0-9 -]+', raw):
            raise forms.ValidationError('Usa sólo números, espacios o guiones.')
        raw = re.sub('[ -]', '', raw)
        from dgii_mock.identification import valida
        if not valida(raw):
            raise forms.ValidationError('Identificación no válida; verifica sus dígitos.')
        cert_path = Path(settings.LOCAL_XML_SIGNING_DIR)/'certificado.pem'
        if cert_path.exists():
            from cryptography.x509.oid import NameOID
            try:
                cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
                subjects = cert.subject.get_attributes_for_oid(NameOID.SERIAL_NUMBER)
                if len(subjects) != 1 or subjects[0].value != raw:
                    raise forms.ValidationError('El RNC debe corresponder al certificado instalado. Revisa el material de firma antes de cambiarlo.')
            except (ValueError, OSError):
                raise forms.ValidationError('El certificado instalado no se puede leer. Revisa el material de firma.')
        return raw


class SecuenciaForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput)
    siguiente = forms.IntegerField(label='Siguiente número', min_value=1, max_value=10000000000)
    limite = forms.IntegerField(label='Último número del rango local', min_value=1, max_value=9999999999)
    activa = forms.BooleanField(label='Permitir nuevas emisiones', required=False)
    vencimiento = forms.DateField(label='Vencimiento', widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))

    def clean(self):
        data = super().clean()
        if data.get('limite') is not None and data.get('siguiente') is not None and data['limite'] < data['siguiente']-1:
            self.add_error('limite', 'El límite no puede quedar por debajo de los números consumidos.')
        if data.get('activa') and data.get('vencimiento') and data['vencimiento'] < date.today():
            self.add_error('vencimiento', 'No puedes activar un rango vencido.')
        return data


def revision(value):
    return sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def datos_secuencia(seq):
    return {name: getattr(seq, name) for name in ('siguiente', 'limite', 'activa', 'vencimiento')}


def estado_firma(rnc):
    root = Path(settings.LOCAL_XML_SIGNING_DIR)
    try:
        cert = x509.load_pem_x509_certificate((root/'certificado.pem').read_bytes())
        info = {'huella': cert.fingerprint(hashes.SHA256()).hex(), 'vencimiento': cert.not_valid_after_utc}
        comprobar_certificado(cert, rnc)
        info['valido'] = True
        info['estado'] = 'Certificado público vigente para el emisor.'
        if not all((root/name).is_file() for name in ('clave.pem', 'clave.password')):
            info['estado'] = 'Falta material privado de firma.'
            info['valido'] = False
        return info
    except (OSError, ValueError) as error:
        return {'estado': 'Certificado ausente o inválido. Revisa la instalación de firma.'}


@require_http_methods(['GET', 'POST'])
def configuracion(request):
    managed = getattr(settings,'LOCAL_ENTITY_MANAGED',True)
    initial_saved = False
    if request.method=='POST' and managed and request.POST.get('accion') in {'31','32'}:
        raise PermissionDenied('La numeración de demostración se gestiona automáticamente.')
    def prepare_saved_company():
        from frontend_data.installation import prepare_company
        try:
            prepare_company()
        except Exception:
            logging.getLogger(__name__).exception('No se pudo preparar la empresa guardada.')
            messages.error(request,'La empresa quedó guardada, pero su preparación no pudo completarse. Vuelve a guardar para reintentarlo; los datos existentes se conservan.')
    with transaction.atomic():
        config = ConfiguracionEmisor.objects.select_for_update().get(pk='principal')
        initial_setup = managed and company_setup_required(config.datos)
        sequences = list(SecuenciaLocal.objects.select_for_update().order_by('tipo_ecf'))
        action = request.POST.get('accion')
        emitter_form = EmisorForm(request.POST if request.method == 'POST' and action == 'emisor' else None,
            initial={**config.datos, 'revision': revision(config.datos)})
        sequence_forms = [] if managed else [(seq, SecuenciaForm(request.POST if request.method == 'POST' and action == seq.tipo_ecf else None,
            prefix='e'+seq.tipo_ecf, initial={**datos_secuencia(seq), 'revision': revision(datos_secuencia(seq))})) for seq in sequences]
        if request.method == 'POST':
            if action == 'emisor' and emitter_form.is_valid():
                data = dict(emitter_form.cleaned_data)
                if data.pop('revision') != revision(config.datos):
                    emitter_form.add_error(None, 'La configuración cambió. Recarga la pantalla antes de guardar.')
                else:
                    raw = data['rnc_raw']
                    data.update(rnc=(f'{raw[0]}-{raw[1:3]}-{raw[3:8]}-{raw[8:]}' if len(raw)==9 else f'{raw[:3]}-{raw[3:10]}-{raw[10:]}'),
                                direccion_linea1=data['direccion'])
                    old = config.datos
                    config.datos = {**old, **data}
                    if initial_setup:
                        config.datos['_configuracion_inicio_pendiente'] = True
                    config.save(update_fields=['datos'])
                    if managed and not initial_setup:
                        transaction.on_commit(prepare_saved_company)
                    registrar(request, 'Configuración del emisor actualizada', cambios={'antes': old, 'despues': config.datos})
                    if initial_setup:
                        initial_saved = True
                    else:
                        messages.success(request, 'Datos de la empresa guardados. La preparación para emitir es automática.' if managed else 'Emisor actualizado. Los documentos emitidos conservan sus datos históricos.')
                        return redirect('core:configuracion')
            elif action in {'31', '32'}:
                for seq, form in sequence_forms:
                    if seq.tipo_ecf != action or not form.is_valid():
                        continue
                    data = dict(form.cleaned_data)
                    if data.pop('revision') != revision(datos_secuencia(seq)):
                        form.add_error(None, 'El contador cambió. Recarga la pantalla antes de guardar.')
                    elif data['siguiente'] < seq.siguiente:
                        form.add_error('siguiente', 'No puedes retroceder el contador ni reutilizar números.')
                    else:
                        old = datos_secuencia(seq)
                        # Validar también el historial, independientemente del contador.
                        from frontend_data.models import FacturaRegistro, OperacionEmision
                        used = [op.numero for op in OperacionEmision.objects.filter(secuencia=seq)]
                        used.extend(int(f.e_ncf[3:]) for f in FacturaRegistro.objects.filter(tipo_ecf=action)
                                    if re.fullmatch(r'E'+action+r'[0-9]{10}', f.e_ncf))
                        if data['siguiente'] <= max(used, default=0):
                            form.add_error('siguiente', 'El número ya está reservado o aparece en el historial.')
                            continue
                        for name, value in data.items():
                            setattr(seq, name, value)
                        seq.save()
                        registrar(request, 'Rango local actualizado', 'E'+action,
                            {'antes': {k:str(v) for k,v in old.items()}, 'despues': {k:str(v) for k,v in data.items()}})
                        messages.success(request, 'Rango local actualizado. Revisa también el rango independiente de la entidad.')
                        return redirect('core:configuracion')
    if initial_saved:
        from frontend_data.installation import prepare_company
        try:
            if not prepare_company():
                raise ValueError('La empresa no pudo prepararse.')
            with transaction.atomic():
                saved_config = ConfiguracionEmisor.objects.select_for_update().get(pk='principal')
                saved_config.datos.pop('_configuracion_inicio_pendiente', None)
                saved_config.save(update_fields=['datos'])
        except Exception:
            logging.getLogger(__name__).exception('No se pudo completar la configuración de inicio.')
            messages.error(request, 'Tus datos quedaron guardados. No pudimos completar la preparación; vuelve a pulsar «Finalizar configuración» para reintentarlo.')
            return redirect('core:configuracion')
        messages.success(request, 'Configuración de inicio completada. Tu empresa está lista para comenzar.')
        return redirect('core:inicio')
    if initial_setup:
        for field in emitter_form.fields.values():
            field.widget.attrs['class'] = 'form-control'
        emitter_form.fields['rnc_raw'].widget.attrs.update(autofocus=True, inputmode='numeric')
        return render(request, 'usuarios/configuracion_inicio.html', {'form': emitter_form, 'paso': 2})
    return render(request, 'core/configuracion.html', {'emisor_form': emitter_form, 'secuencias': sequence_forms,
        'mock_interno':managed,'empresa_configurada':company_configured(config.datos),
        'firma': estado_firma(config.datos['rnc_raw']), 'entidad_url': settings.LOCAL_ENTITY_URL,
        'consulta_url': settings.LOCAL_VERIFICATION_BASE_URL})
