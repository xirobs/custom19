# -*- coding: utf-8 -*-
"""Filtro por fecha (día-mes-año) para las listas de asegurados de los portales."""
from datetime import datetime

DATE_FIELDS = {
    'alta': 'date_start',   # Fecha de alta del seguro
    'carga': 'load_date',   # Fecha en que se cargó a la plataforma
    'baja': 'date_end',     # Fecha de baja
}


def _parse(value):
    value = (value or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def date_filter(fecha, desde, hasta):
    """Devuelve (dominio, valores para la plantilla). Para un solo día, pon la misma fecha en ambos."""
    fecha = fecha if fecha in DATE_FIELDS else 'alta'
    field = DATE_FIELDS[fecha]
    start, end = _parse(desde), _parse(hasta)
    if start and end and start > end:
        start, end = end, start
    domain = []
    if start:
        domain.append((field, '>=', start))
    if end:
        domain.append((field, '<=', end))
    values = {'fecha': fecha, 'desde': start.isoformat() if start else '',
              'hasta': end.isoformat() if end else ''}
    return domain, values
