"""Local-calendar date and time intervals with an exclusive upper bound."""

import calendar
import datetime as dt
import re


MONTHS = (
    'enero ene january jan', 'febrero feb february', 'marzo mar march',
    'abril abr april apr', 'mayo may', 'junio jun june', 'julio jul july',
    'agosto ago august aug', 'septiembre setiembre sep sept set september',
    'octubre oct october', 'noviembre nov november', 'diciembre dic december dec',
)
MONTH = {alias: number for number, group in enumerate(MONTHS, 1) for alias in group.split()}
WEEKDAY = {
    alias: number
    for number, group in enumerate(('lunes lun monday mon', 'martes mar tuesday tue',
                                    'miercoles mie wednesday wed', 'jueves jue thursday thu',
                                    'viernes vie friday fri', 'sabado sab saturday sat',
                                    'domingo dom sunday sun'))
    for alias in group.split()
    if alias != 'mar'  # The shared abbreviation means March.
}
UNITS = {
    alias: unit
    for unit, group in {
        'seconds': 'segundo segundos second seconds secs sec s',
        'minutes': 'minuto minutos minute minutes mins min',
        'hours': 'hora horas hour hours hrs hr h',
        'days': 'dia dias day days d',
        'weeks': 'semana semanas week weeks w',
        'months': 'mes meses month months',
        'years': 'ano anos year years',
    }.items()
    for alias in group.split()
}


def add_months(day, count):
    year, month = divmod(day.year * 12 + day.month - 1 + count, 12)
    month += 1
    return day.replace(year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1]))


def midnight(day):
    return dt.datetime.combine(day, dt.time()).timestamp()


def span(start, end, label=None):
    return midnight(start), midnight(end), label or f'{start:%Y-%m-%d} a {end - dt.timedelta(days=1):%Y-%m-%d}'


def period(text, now):
    """Read normalized words and return (start timestamp, end timestamp, label)."""
    today = now.date()
    day = dt.timedelta(days=1)
    named = {'hoy': 0, 'today': 0, 'ayer': -1, 'yesterday': -1, 'antier': -2, 'anteayer': -2,
             'day before yesterday': -2, 'manana': 1, 'tomorrow': 1}
    if text in named:
        start = today + day * named[text]
        return span(start, start + day, f'{text.capitalize()} ({start:%Y-%m-%d})')
    if text in WEEKDAY:
        start = today - day * ((today.weekday() - WEEKDAY[text]) % 7)
        return span(start, start + day)
    if text in {'mtd', 'qtd', 'ytd'}:
        month = {'mtd': today.month, 'qtd': 1 + 3 * ((today.month - 1) // 3), 'ytd': 1}[text]
        return span(today.replace(month=month, day=1), today + day)
    parts = text.split()
    if len(parts) == 3 and parts[1] == 'de':
        parts.pop(1)
    if parts and parts[0] in MONTH and (len(parts) == 1 or re.fullmatch(r'\d{4}', parts[1]) and len(parts) == 2):
        year = int(parts[1]) if len(parts) == 2 else today.year
        start = dt.date(year, MONTH[parts[0]], 1)
        label = MONTHS[start.month - 1].split()[0].capitalize()
        return span(start, add_months(start, 1), f'{label} {start.year}')
    if re.fullmatch(r'\d{4}', text):
        start = dt.date(int(text), 1, 1)
        return span(start, add_months(start, 12), text)
    if match := re.fullmatch(r'(?:q([1-4])|([1-4])(?:er|o)? trimestre|([12])(?:er|o)? semestre)(?: (\d{4}))?', text):
        quarter, natural_quarter, semester, year = match.groups()
        width, number = (6, int(semester)) if semester else (3, int(quarter or natural_quarter))
        start = dt.date(int(year or today.year), (number - 1) * width + 1, 1)
        return span(start, add_months(start, width))
    if match := re.fullmatch(r'(?:ultim[oa]s?|last|hace) (\d{1,5}) (\w+)', text):
        number, alias = match.groups()
        unit = UNITS.get(alias)
        if not unit:
            return None
        count = int(number)
        if unit in {'seconds', 'minutes', 'hours'}:
            end = now.timestamp()
            start = end - dt.timedelta(**{unit: count}).total_seconds()
            return (start, start + 1 if text.startswith('hace ') else end + 0.000001, text.capitalize())
        start = (add_months(today, -count * (12 if unit == 'years' else 1))
                 if unit in {'months', 'years'} else today - dt.timedelta(**{unit: count}))
        return span(start, start + day if text.startswith('hace ') else today + day, text.capitalize())
    if match := re.fullmatch(r'(esta?|este|this|last|next|proxim[oa]) (semana|mes|ano|week|month|year)|'
                             r'(semana|mes|ano) (pasad[oa]|proxim[oa])', text):
        prefix, unit, trailing_unit, suffix = match.groups()
        unit = {'week': 'semana', 'month': 'mes', 'year': 'ano'}.get(unit, unit) or trailing_unit
        shift = -1 if prefix == 'last' or (suffix or '').startswith('pasad') else (
            1 if prefix == 'next' or (prefix or suffix or '').startswith('proxim') else 0)
        if unit == 'semana':
            start = today - day * today.weekday() + day * (7 * shift)
            return span(start, start + day * 7, f'{text.capitalize()} ({start:%Y-%m-%d})')
        width = 1 if unit == 'mes' else 12
        start = add_months(today.replace(month=today.month if width == 1 else 1, day=1), width * shift)
        return span(start, add_months(start, width), f'{text.capitalize()} ({start:%Y-%m})')
    if re.fullmatch(r'\d{4}-\d\d(?:-\d\d)?', text):
        start = dt.date.fromisoformat(text if len(text) == 10 else text + '-01')
        return span(start, start + day if len(text) == 10 else add_months(start, 1))
    if re.fullmatch(r'\d{4}-\d\d-\d\dt\d\d:\d\d(?::\d\d)?', text):
        start = dt.datetime.fromisoformat(text.upper()).timestamp()
        return start, start + (60 if len(text) == 16 else 1), text.upper()
    if match := re.fullmatch(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', text):
        date, month, year = map(int, match.groups())
        start = dt.date(year, month, date)
        return span(start, start + day)
    if match := re.fullmatch(r'(\d{1,2}) (?:de )?(\w+)(?: (?:de )?(\d{4}))?', text):
        date, alias, year = match.groups()
        if alias in MONTH:
            start = dt.date(int(year or today.year), MONTH[alias], int(date))
            return span(start, start + day)
    return None
