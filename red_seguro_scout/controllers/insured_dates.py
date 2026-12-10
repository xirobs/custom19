# -*- coding: utf-8 -*-
"""Filtro por fecha (día-mes-año) para las listas de asegurados de los portales."""
import calendar
from datetime import date, datetime

DATE_FIELDS = {
    'alta': 'date_start',   # Fecha de alta del seguro
    'carga': 'load_date',   # Fecha en que se cargó a la plataforma
    'baja': 'date_end',     # Fecha de baja
    'certificado': 'certificate_date',  # Día en que se anexó su certificado
}
DATE_LABELS = {'alta': 'fecha de alta', 'carga': 'fecha de carga', 'baja': 'fecha de baja',
               'certificado': 'certificado recibido'}
MONTHS = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre',
          'octubre', 'noviembre', 'diciembre')


def _parse(value):
    value = (value or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _month(value):
    try:
        year, month = (int(x) for x in (value or '').split('-')[:2])
        return date(year, month, 1)
    except (TypeError, ValueError):
        return None


def _fmt(day):
    return day.strftime('%d/%m/%Y')


def month_label(day):
    return '%s %s' % (MONTHS[day.month - 1].capitalize(), day.year)


def date_filter(fecha, desde, hasta, mes=None):
    """Devuelve (dominio, valores para la plantilla).

    ``mes`` (AAAA-MM) filtra el mes completo; si no, ``desde``/``hasta`` (una sola = de ahí en
    adelante o hasta ahí; las dos iguales = ese día)."""
    fecha = fecha if fecha in DATE_FIELDS else 'alta'
    field = DATE_FIELDS[fecha]
    first = _month(mes)
    if first:
        start = first
        end = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    else:
        start, end = _parse(desde), _parse(hasta)
        if start and end and start > end:
            start, end = end, start
    domain = []
    if start:
        domain.append((field, '>=', start))
    if end:
        domain.append((field, '<=', end))
    if first:
        summary = 'Con %s en %s' % (DATE_LABELS[fecha], month_label(first).lower())
    elif start and end and start == end:
        summary = 'Con %s el %s' % (DATE_LABELS[fecha], _fmt(start))
    elif start and end:
        summary = 'Con %s del %s al %s' % (DATE_LABELS[fecha], _fmt(start), _fmt(end))
    elif start:
        summary = 'Con %s desde el %s' % (DATE_LABELS[fecha], _fmt(start))
    elif end:
        summary = 'Con %s hasta el %s' % (DATE_LABELS[fecha], _fmt(end))
    else:
        summary = ''
    values = {
        'fecha': fecha, 'mes': first.strftime('%Y-%m') if first else '',
        'desde': '' if first else (start.isoformat() if start else ''),
        'hasta': '' if first else (end.isoformat() if end else ''),
        'date_summary': summary,
    }
    return domain, values


def month_options(env, domain, fecha):
    """Meses que tienen asegurados (con los demás filtros), del más reciente al más antiguo."""
    field = DATE_FIELDS.get(fecha, 'date_start')
    rows = env['rss.insured']._read_group(domain + [(field, '!=', False)], ['%s:month' % field], ['__count'])
    months = sorted(((m, n) for m, n in rows if m), key=lambda r: r[0], reverse=True)
    return [(m.strftime('%Y-%m'), month_label(m), n) for m, n in months]


def other_date_hint(env, base_domain, date_domain, fecha):
    """Si la fecha elegida no da resultados, cuenta cuántos habría con las otras fechas."""
    if not date_domain:
        return ''
    field = DATE_FIELDS[fecha]
    hints = []
    for other in ('carga', 'certificado', 'alta', 'baja'):
        if other == fecha:
            continue
        other_domain = [(DATE_FIELDS[other], op, value) if f == field else (f, op, value)
                        for f, op, value in date_domain]
        count = env['rss.insured'].search_count(base_domain + other_domain)
        if count:
            hints.append('%s con %s' % (count, DATE_LABELS[other]))
    if not hints:
        return ''
    return 'En ese periodo no hay asegurados con %s, pero sí %s. Cámbialo en «Filtrar por».' % (
        DATE_LABELS[fecha], ' y '.join(hints))


def insured_order(orden, fecha):
    """Orden de la lista: por grupo y nombre, o lo más reciente primero según la fecha elegida."""
    if orden == 'recientes':
        field = DATE_FIELDS.get(fecha, 'date_start')
        return '%s desc nulls last, create_date desc, id desc' % field
    return None
