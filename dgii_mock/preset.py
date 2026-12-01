"""Política fija del mock de producto; independiente de los registros del usuario."""
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
from types import SimpleNamespace
from django.conf import settings


@lru_cache(maxsize=1)
def profile():
    return json.loads((Path(__file__).parent/'fixtures'/'preset_v1.json').read_text(encoding='utf-8'))


def managed():
    return getattr(settings, 'LOCAL_ENTITY_MANAGED', True)


def policy():
    if managed():
        return SimpleNamespace(automatico=True, escenario='normal', demora_segundos=0, rnc_autorizado='')
    from .models import ConfiguracionEntidad
    return ConfiguracionEntidad.objects.get(pk='principal')


def party_allowed(identification, *, emitter=False, credit=False):
    from .identification import valida
    if not valida(identification):
        return False
    record = next((p for p in profile()['contribuyentes'] if p['identificacion']==identification), None)
    if record is None:
        return True  # Caso general simulado; no acredita inscripción real.
    return record['activo'] and (not emitter or record['emisor']) and (not credit or record['receptor_credito'])


def sequence_allowed(kind, number, emission, declared=None):
    data = profile()
    end = date.fromisoformat(data['vencimiento'])
    valid = kind in data['tipos'] and data['secuencia_desde'] <= number <= data['secuencia_hasta'] and emission <= end
    return valid and (declared is None or emission <= declared <= end)
