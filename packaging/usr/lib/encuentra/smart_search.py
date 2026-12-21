"""Parse intelligent searches without executing commands or resolving remote files."""

from dataclasses import dataclass
import datetime as dt
from decimal import Decimal
import fnmatch
import json
from pathlib import Path
import re
import unicodedata

from search_dates import UNITS, period


VOCAB = json.loads(Path(__file__).with_name('search_vocabulary.json').read_text(encoding='utf-8'))
SIZES = {
    alias: power
    for exponent, prefix, full in zip(range(1, 6), 'kmgtp',
                                     ('kilo', 'mega', 'giga', 'tera', 'peta'))
    for suffix, power in (('b', 1000**exponent), ('ib', 1024**exponent))
    for alias in ([prefix + suffix, full + 'byte', full + 'bytes'] if suffix == 'b'
                  else [prefix + suffix, ('kibi','mebi','gibi','tebi','pebi')[exponent-1]+'byte',
                        ('kibi','mebi','gibi','tebi','pebi')[exponent-1]+'bytes'])
}
SIZES.update({'b': 1, 'byte': 1, 'bytes': 1})
SIZE_WORDS = {
    'vacio': 'empty', 'vacia': 'empty', 'vacios': 'empty', 'vacias': 'empty', 'empty': 'empty',
    'pequeno': 'small', 'pequenos': 'small', 'pequenas': 'small', 'ligero': 'small', 'ligeros': 'small',
    'mediano': 'medium', 'medianos': 'medium', 'medianas': 'medium',
    'grande': 'large', 'grandes': 'large', 'pesado': 'heavy', 'pesados': 'heavy',
    'enorme': 'huge', 'enormes': 'huge',
}
for name in tuple(SIZE_WORDS):
    if name.endswith('o'):
        SIZE_WORDS.setdefault(name[:-1] + 'a', SIZE_WORDS[name])
        SIZE_WORDS.setdefault(name + 's', SIZE_WORDS[name])
        SIZE_WORDS.setdefault(name[:-1] + 'as', SIZE_WORDS[name])
CATEGORY = {alias: key for key, group in VOCAB['categories'].items() for alias in group['aliases']}
LOCATION = {alias: key for key, group in VOCAB['locations'].items() for alias in group['aliases']}
PROFESSIONAL = {alias: key for key, group in VOCAB['professional'].items() for alias in group['aliases']}
EXTENSIONS = {ext for group in VOCAB['categories'].values() for ext in group['extensions']}
STOP = set('de del el la los las en por que con a al un una busca buscar dame muestra todos todas solo mis the of in'.split())
FILE_WORDS = set('archivo archivos fichero ficheros file files'.split())
FOLDER_WORDS = set('carpeta carpetas directorio directorios folder folders directory directories'.split())
COMPARATORS = {
    'mayores de': '>', 'mayor de': '>', 'mayor que': '>', 'mas de': '>', 'greater than': '>',
    'menores de': '<', 'menor de': '<', 'menor que': '<', 'menos de': '<', 'less than': '<',
    'al menos': '>=', 'at least': '>=', 'como maximo': '<=', 'at most': '<=',
    'igual a': '=', 'diferente de': '!=',
}
TEXT_OPERATORS = {
    'empiecen con': 'prefix', 'empieza con': 'prefix', 'empiezan con': 'prefix',
    'comienza por': 'prefix', 'comiencen por': 'prefix', 'starts with': 'prefix',
    'termina con': 'suffix', 'terminen con': 'suffix', 'ends with': 'suffix',
    'coincidencia exacta': 'exact', 'palabra completa': 'word', 'nombre parecido': 'similar',
    'contiene': 'content', 'contienen': 'content', 'incluye': 'contains', 'includes': 'contains',
}
COLON_FIELDS = {
    'name': 'name', 'nombre': 'name', 'filename': 'name', 'path': 'path', 'ruta': 'path',
    'stem': 'stem', 'nombre-sin-extension': 'stem',
    'path-part': 'parent', 'directorio-padre': 'parent',
    'full-path-length': 'path_length', 'fullpathlen': 'path_length',
    'path-length': 'path_length', 'longitud-ruta': 'path_length',
    'len': 'name_length', 'name-length': 'name_length', 'namelen': 'name_length',
    'longitud-nombre': 'name_length',
    'ext': 'ext', 'extension': 'ext', 'size': 'size', 'tamano': 'size', 'size-on-disk': 'allocated',
    'date-modified': 'modified', 'datemodified': 'modified', 'dm': 'modified', 'modified': 'modified',
    'date-created': 'created', 'datecreated': 'created', 'dc': 'created', 'creado': 'created',
    'fecha': 'modified', 'fecha-modificacion': 'modified',
    'date-accessed': 'accessed', 'dateaccessed': 'accessed', 'da': 'accessed',
    'parent': 'parent', 'parent-path': 'parent', 'in': 'location', 'ubicacion': 'location',
    'content': 'content', 'contenido': 'content', 'artista': 'artist',
    'length': 'duration', 'duration': 'duration', 'duracion': 'duration',
    'width': 'width', 'ancho': 'width', 'height': 'height', 'alto': 'height',
    'artist': 'artist', 'album': 'album', 'genero': 'genre', 'genre': 'genre',
    'composer': 'composer', 'compositor': 'composer', 'title': 'title', 'titulo': 'title',
    'author': 'author', 'autor': 'author', 'subject': 'subject', 'asunto': 'subject',
    'pages': 'pages', 'paginas': 'pages', 'word-count': 'words', 'palabras': 'words',
    'sender': 'sender', 'remitente': 'sender', 'recipient': 'recipient', 'destinatario': 'recipient',
    'camera-make': 'camera_make', 'fabricante': 'camera_make', 'camera-model': 'camera_model',
    'modelo-camara': 'camera_model', 'iso-speed': 'iso_speed', 'orientacion': 'orientation',
    'orientation': 'orientation', 'fecha-captura': 'date_taken', 'date-taken': 'date_taken',
    'focal-length': 'focal_length', 'distancia-focal': 'focal_length', 'aperture': 'aperture',
    'apertura': 'aperture', 'exposure-time': 'exposure', 'exposicion': 'exposure',
    'codec': 'codec', 'fps': 'fps', 'frame-rate': 'fps', 'bitrate': 'bitrate',
    'channels': 'channels', 'canales': 'channels', 'sample-rate': 'sample_rate',
    'company': 'company', 'empresa': 'company', 'comments': 'comment',
    'archive-count': 'archive_count', 'elementos-contenidos': 'archive_count',
    'uncompressed-size': 'uncompressed', 'tamano-descomprimido': 'uncompressed',
    'archive-names': 'archive_names', 'nombres-contenidos': 'archive_names',
    'owner': 'owner', 'propietario': 'owner', 'permissions': 'mode', 'permisos': 'mode',
    'file-name-length': 'name_length', 'filename-length': 'name_length',
}
MODIFIERS = {
    'case': 'case', 'nocase': 'nocase', 'diacritics': 'accent', 'no-diacritics': 'noaccent',
    'whole-word': 'word', 'ww': 'word', 'exact': 'exact', 'whole-filename': 'exact',
    'regex': 'regex', 'wildcards': 'glob', 'path': 'path', 'start-with': 'prefix', 'end-with': 'suffix',
}
DEFERRED_NUMERIC = {
    'duration', 'width', 'height', 'pages', 'words', 'bitrate', 'channels',
    'sample_rate', 'fps', 'archive_count', 'uncompressed', 'iso_speed', 'orientation',
    'focal_length', 'aperture', 'exposure',
}
DEFERRED = DEFERRED_NUMERIC | {
    'content', 'artist', 'album', 'genre', 'composer', 'title', 'author',
    'subject', 'sender', 'recipient', 'codec', 'company', 'comment', 'archive_names',
    'camera_make', 'camera_model', 'date_taken',
}
WINDOWS_OR_PENDING = {'date-taken', 'date-printed', 'date-saved', 'date-sent', 'date-received',
                      'fecha de captura', 'fecha de impresion', 'fecha de guardado',
                      'fecha de envio', 'fecha de recepcion',
                      'pages', 'words', 'child-count', 'author', 'album', 'bitrate', 'fps', 'codec'}
PROPERTY_DATES = {'modificado': 'modified', 'creado': 'created', 'accedido': 'accessed'}
SORTS = {'nombre': 'name', 'name': 'name', 'fecha': 'modified', 'date': 'modified',
         'tamano': 'size', 'size': 'size', 'tipo': 'type', 'type': 'type'}

TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|(?<!\S)<(?=\s|[^=\d])|>(?=\s|$)|[()|]|[^\s"()|<>]+(?:[<>]=?[^\s"()|<>]+)?|[<>]=?[^\s"()|<>]*')
LIMIT = 1000
MAX_QUERY = 4096


class QueryError(ValueError):
    pass


@dataclass(frozen=True)
class Atom:
    field: str
    operation: str
    value: object
    label: str = ''
    flags: tuple = ()


@dataclass(frozen=True)
class Group:
    operator: str
    items: tuple


@dataclass(frozen=True)
class Query:
    tree: Group
    order: str
    limit: int | None
    summary: str
    deferred: tuple


def fold(value, *, case=False, accent=False):
    value = str(value)
    if not case:
        value = value.casefold()
    value = unicodedata.normalize('NFD', value)
    if not accent:
        value = ''.join(character for character in value if not unicodedata.combining(character))
    return value


def quantity_unit(text):
    match = re.search(r'[a-z]+$', fold(text))
    return match[0] if match else ''


def quantity(text, field):
    text = fold(text)
    if field == 'mode':
        if not re.fullmatch(r'[0-7]{3,4}', text):
            raise QueryError('Usa permisos en octal, por ejemplo permissions:644.')
        return int(text, 8)
    match = re.fullmatch(r'(\d+(?:[.,]\d+)?)\s*([a-z]*)', text)
    if not match or len(match[1]) > 24:
        raise QueryError(f'Cantidad inválida: {text}')
    raw, unit = match.groups()
    scales = SIZES if field in {'size', 'allocated', 'uncompressed'} else {}
    if field == 'duration':
        scales = {word: scale for word, key in UNITS.items()
                  if (scale := {'seconds': 1, 'minutes': 60, 'hours': 3600}.get(key))}
        scales['m'] = 60
    if unit and unit not in scales:
        raise QueryError(f'Unidad no disponible: {unit}')
    value = Decimal(raw.replace(',', '.')) * scales.get(unit, 1)
    if value > 2**63 - 1:
        raise QueryError('Cantidad fuera del rango de SQLite.')
    return float(value) if value % 1 else int(value)


def tokenize(text):
    if len(text) > MAX_QUERY:
        raise QueryError(f'La consulta admite hasta {MAX_QUERY} caracteres.')
    tokens = []
    position = 0
    for match in TOKEN.finditer(text):
        if text[position:match.start()].strip():
            raise QueryError('Revisa los operadores o las comillas.')
        raw = match[0]
        quoted = raw.startswith('"')
        if quoted:
            raw = re.sub(r'\\(["\\])', r'\1', raw[1:-1])
        tokens.append((raw, quoted))
        position = match.end()
    if text[position:].strip() or len(tokens) > 128:
        raise QueryError('Consulta incompleta o demasiado compleja.')
    return tokens


class Parser:
    def __init__(self, text, now):
        self.tokens = tokenize(text)
        self.words = [fold(raw) if not quoted else '' for raw, quoted in self.tokens]
        self.now = now
        self.index = 0
        self.sort = 'name'
        self.result_limit = None
        self.audio_context = False

    def peek(self):
        return self.words[self.index] if self.index < len(self.words) else ''

    def consume(self):
        raw, quoted = self.tokens[self.index]
        self.index += 1
        return raw, quoted

    def phrase(self, choices, maximum=5):
        for width in range(min(maximum, len(self.words) - self.index), 0, -1):
            phrase = ' '.join(self.words[self.index:self.index + width])
            if phrase in choices:
                return phrase, width
        return '', 0

    def expression(self, nested=False):
        alternatives, conjuncts = [], []
        negate = False
        waiting = False
        while self.index < len(self.tokens):
            word = self.peek()
            if word in {')', '>'}:
                if nested != word:
                    raise QueryError('Agrupación sin apertura compatible.')
                break
            if word in {'or', 'o', '|', 'and', 'y'}:
                self.consume()
                if not conjuncts or negate or waiting:
                    raise QueryError('Falta una condición junto a un operador.')
                if word in {'or', 'o', '|'}:
                    alternatives.append(Group('and', tuple(conjuncts)))
                    conjuncts.clear()
                waiting = True
                continue
            if word in {'not', 'no', 'sin', 'excepto', 'excluir', '!'} or word.startswith('!') and not word.startswith('!='):
                if word == 'no' and self.words[self.index:self.index+2] == ['no', 'disponible']:
                    pass
                elif negate:
                    raise QueryError('Usa una agrupación para combinar negaciones.')
                else:
                    if word.startswith('!') and word != '!':
                        raw, quoted = self.tokens[self.index]
                        self.tokens[self.index] = raw[1:], quoted
                        self.words[self.index] = word[1:]
                    else:
                        self.consume()
                    negate = True
                    continue
            if word in {'(', '<'}:
                self.consume()
                node = self.expression(')' if word == '(' else '>')
                if self.index == len(self.tokens):
                    raise QueryError('Falta cerrar una agrupación.')
                self.consume()
            else:
                node = self.atom()
            if node:
                conjuncts.append(Group('not', (node,)) if negate else node)
                negate = False
                waiting = False
        if negate or waiting or (nested and not conjuncts):
            raise QueryError('Falta una condición junto a un operador.')
        if alternatives:
            alternatives.append(Group('and', tuple(conjuncts)))
            return Group('or', tuple(alternatives))
        return Group('and', tuple(conjuncts))

    def date_atom(self, field='modified'):
        start = self.index
        word = self.peek()
        directions = {'antes de': 'before', 'before': 'before', 'despues de': 'after', 'after': 'after',
                      'desde': 'from', 'hasta': 'until', 'entre': 'between', 'between': 'between'}
        phrase, width = self.phrase(directions, 2)
        self.index += width
        value = self.read_period()
        if not value:
            self.index = start
            return None
        begin, end, label = value
        if phrase and directions[phrase] == 'between':
            if self.peek() not in {'y', 'and', 'a'}:
                raise QueryError('Indica ambos extremos del intervalo de fechas.')
            self.consume()
            other = self.read_period()
            if not other or other[1] <= begin:
                raise QueryError('Intervalo de fechas inválido.')
            end, label = other[1], f'{label} a {other[2]}'
        elif phrase:
            direction = directions[phrase]
            label = f'{phrase.capitalize()} {label}'
            begin, end = {'before': (None, begin), 'after': (end, None),
                          'from': (begin, None), 'until': (None, end)}[direction]
        if field != 'modified':
            label = f'{"Creación" if field == "created" else "Acceso"} · {label}'
        return Atom(field, 'range', (begin, end), label)

    def read_period(self):
        for width in range(min(len(self.words) - self.index, 6), 0, -1):
            phrase = ' '.join(self.words[self.index:self.index + width])
            try:
                interval = period(phrase, self.now)
            except (ValueError, OverflowError):
                raise QueryError(f'Fecha fuera de rango o inválida: {phrase}') from None
            if interval:
                self.index += width
                return interval
        return None

    def numeric_atom(self, field, raw, label=None):
        if raw == 'unknown':
            return Atom(field, 'unknown', None, label or f'{field} desconocido')
        if '..' in raw:
            first, last = (value.strip() for value in raw.split('..', 1))
            if field in {'size', 'allocated', 'uncompressed', 'duration'}:
                first_unit, last_unit = quantity_unit(first), quantity_unit(last)
                if not first_unit and last_unit:
                    first += ' ' + last_unit
                elif not last_unit and first_unit:
                    last += ' ' + first_unit
            lower, upper = quantity(first, field), quantity(last, field)
            if upper < lower:
                raise QueryError('El límite superior es menor que el inferior.')
            return Atom(field, 'closed_range', (lower, upper), label or raw)
        match = re.fullmatch(r'(<=|>=|!=|==|=|<|>)?\s*(.+)', raw)
        if not match:
            raise QueryError('Falta la cantidad.')
        return Atom(field, (match[1] or '=').replace('==', '='), quantity(match[2], field), label or raw)

    def atom(self):
        start = self.index
        word = self.peek()
        raw, quoted = self.consume()
        if quoted:
            return Atom('name', 'contains', raw, f'«{raw}»', ('case', 'accent'))
        if word in {'sort:', 'orden:'} or word.startswith(('sort:', 'orden:')):
            value = word.split(':', 1)[1] or self.peek()
            if word.endswith(':') and self.peek():
                self.consume()
            key, _, direction = value.partition('-')
            if key not in SORTS or direction not in {'', 'asc', 'desc'}:
                raise QueryError('Usa orden:nombre, orden:fecha, orden:tamaño u orden:tipo con -asc o -desc.')
            self.sort = SORTS[key] + ('-desc' if direction == 'desc' else '')
            return None
        if word in {'primeros', 'primeras', 'ultimos', 'ultimas', 'first', 'last'}:
            following = self.words[self.index:self.index + 2]
            if following and following[0].isdigit() and (len(following) == 1 or following[1] not in UNITS):
                self.result_limit = int(self.consume()[0])
                if not 1 <= self.result_limit <= LIMIT:
                    raise QueryError(f'Indica entre 1 y {LIMIT} resultados.')
                self.sort = 'modified-desc' if word in {'ultimos', 'ultimas', 'last'} else 'modified'
                return None
        self.index = start
        category, width = self.phrase(CATEGORY)
        self.index = start + 1
        if width > 1:
            self.index = start + width
            key = CATEGORY[category]
            self.audio_context = key == 'audio'
            return Atom('category', 'in', key, VOCAB['categories'][key]['label'])
        if word in FILE_WORDS | FOLDER_WORDS or word in {'file:', 'folder:'}:
            folder = word in FOLDER_WORDS or word == 'folder:'
            return Atom('kind', '=', 'folder' if folder else 'file', 'Carpetas' if folder else 'Archivos')
        if word in {'nombres', 'nombre'} and self.peek() in {'duplicados', 'duplicado'}:
            self.consume()
            return Atom('duplicates', '=', True, 'Nombres duplicados')
        if word in {'dupe:', 'name-dupe:', 'namedupe:'}:
            return Atom('duplicates', '=', True, 'Nombres duplicados')
        if word in {'empty:', 'vacio:'}:
            return Atom('empty', '=', True, 'Vacío')
        if word in {'hidden:', 'oculto', 'ocultos', 'ocultas'}:
            return Atom('hidden', '=', True, 'Ocultos')
        if word in {'symlink:', 'link:', 'enlace-simbolico'}:
            return Atom('symlink', '=', True, 'Enlace simbólico')
        if word in {'en', 'in'}:
            if self.peek() in {'el', 'la', 'los', 'las'}:
                self.consume()
            location, length = self.phrase(LOCATION, 3)
            if location:
                self.index += length
                return Atom('location', '=', LOCATION[location], VOCAB['locations'][LOCATION[location]]['label'])
            self.index = start + 1
        if word in {'nas', 'smb', 'samba', 'rclone', 'onedrive', 'dropbox', 'usb'}:
            return Atom('location', '=', LOCATION[word], VOCAB['locations'][LOCATION[word]]['label'])
        if word in {'4k', 'uhd'}:
            return Atom('width', '>=', 3840, '4K (ancho ≥ 3840 px)')
        if word in {'reciente', 'recientes', 'recent', 'actualizados', 'nuevos', 'antiguos'}:
            self.sort = 'modified' if word == 'antiguos' else 'modified-desc'
            if word in {'reciente', 'recientes', 'recent'}:
                interval = period('ultimos 14 dias', self.now)
                return Atom('modified', 'range', interval[:2], interval[2])
            return None
        if word.rstrip('s') in PROPERTY_DATES:
            value = self.date_atom(PROPERTY_DATES[word.rstrip('s')])
            if value:
                return value
            if word.rstrip('s') == 'modificado':
                return None
            raise QueryError(f'Indica una fecha para {raw}.')
        if word in SIZE_WORDS:
            choice = SIZE_WORDS[word]
            return Atom('empty' if choice == 'empty' else 'size', 'quality', choice, raw.capitalize())
        if word in {'entre', 'between', 'desde', 'hasta'}:
            candidate = self.read_quantity()
            if candidate:
                field = self.numeric_field(candidate)
                if word in {'entre', 'between'}:
                    if self.peek() not in {'y', 'and', 'a'}:
                        raise QueryError('Indica los dos límites de tamaño o duración.')
                    self.consume()
                    other = self.read_quantity()
                    if not other:
                        raise QueryError('Indica unidades compatibles en ambos límites.')
                    other_field = self.numeric_field(other)
                    if quantity_unit(candidate) and quantity_unit(other) and other_field != field:
                        raise QueryError('Indica unidades compatibles en ambos límites.')
                    if not quantity_unit(candidate):
                        field = other_field
                    return self.numeric_atom(field, candidate + '..' + other)
                return self.numeric_atom(field, ('>=' if word == 'desde' else '<=') + candidate)
        self.index = start
        phrase, width = self.phrase(COMPARATORS)
        if phrase:
            self.index += width
            candidate = self.read_quantity()
            if not candidate:
                raise QueryError(f'Falta una cantidad después de {phrase}.')
            return self.numeric_atom(self.numeric_field(candidate), COMPARATORS[phrase] + candidate,
                                     f'{phrase.capitalize()} {candidate}')
        phrase, width = self.phrase(TEXT_OPERATORS)
        if phrase:
            self.index += width
            if self.index >= len(self.tokens) or self.peek() in {'and', 'or', 'y', 'o', '|', ')', '>'}:
                raise QueryError(f'Falta texto después de {phrase}.')
            text, literal = self.consume()
            operation = TEXT_OPERATORS[phrase]
            return Atom('content' if operation == 'content' else 'name',
                        'contains' if operation == 'content' else operation,
                        text, f'{phrase.capitalize()} {text}', ('case', 'accent') if literal else ())
        if raw == 'SAT':
            self.consume()
            return Atom('name', 'synonyms', ('sat',), 'SAT')
        if value := self.date_atom():
            return value
        phrase, width = self.phrase(CATEGORY)
        if phrase:
            self.index += width
            key = CATEGORY[phrase]
            self.audio_context = key == 'audio'
            group = VOCAB['categories'][key]
            return Atom('category', 'in', key, group['label'])
        phrase, width = self.phrase(WINDOWS_OR_PENDING, 4)
        if phrase:
            raise QueryError(f'Propiedad no disponible: {phrase}.')
        phrase, width = self.phrase(PROFESSIONAL)
        if phrase:
            self.index += width
            key = PROFESSIONAL[phrase]
            return Atom('name', 'synonyms', tuple(dict.fromkeys(VOCAB['professional'][key]['aliases'])), raw)
        self.consume()
        if word in {'de', 'by'} and self.audio_context and self.index < len(self.tokens):
            if self.peek() not in {')', '>', 'o', 'or', 'y', 'and', '|', 'en', 'in'} and not self.read_period_preview():
                names = [self.consume()[0]]
                while self.index < len(self.tokens) and self.peek() not in STOP | {'by', 'and', 'or', 'y', 'o', '|', ')', '>', 'excepto'}:
                    names.append(self.consume()[0])
                name = ' '.join(names)
                return Atom('artist', 'contains', name, f'Artista: {name}')
        if word in STOP:
            return None
        if word in EXTENSIONS or (word.startswith('.') and word[1:] in EXTENSIONS):
            return Atom('ext', 'in', (word.lstrip('.'),), word.upper().lstrip('.'))
        if ':' in word and not word.startswith(('/', 'smb://', 'google-drive://')):
            return self.advanced(raw)
        if word.startswith(('/', 'smb://', 'google-drive://')):
            return Atom('path', 'contains', raw, raw)
        return Atom('name', 'glob' if '*' in raw or '?' in raw else 'contains', raw, raw)

    def read_period_preview(self):
        position = self.index
        try:
            return self.read_period() is not None
        finally:
            self.index = position

    def read_quantity(self):
        word = self.peek()
        if not re.fullmatch(r'\d+(?:[.,]\d+)?(?:[a-z]+)?', word):
            return ''
        self.consume()
        next_word = self.peek()
        if next_word in SIZES or next_word in UNITS or next_word == 'm':
            word += ' ' + self.consume()[0]
        return word

    @staticmethod
    def numeric_field(text):
        unit = re.search(r'[a-z]+$', text)
        return 'duration' if unit and (unit[0] in UNITS or unit[0] == 'm') and unit[0] not in SIZES else 'size'

    def advanced(self, raw):
        flags = []
        key, value = raw.split(':', 1)
        key = fold(key)
        if key == 'path' and fold(value.split(':', 1)[0]) == 'len' and ':' in value:
            key, value = 'path-length', value.split(':', 1)[1]
        while key in MODIFIERS and key != 'path':
            flags.append(MODIFIERS[key])
            if ':' not in value or fold(value.split(':', 1)[0]) not in {*COLON_FIELDS, *MODIFIERS}:
                key = 'name'
                break
            key, value = value.split(':', 1)
            key = fold(key)
        field = COLON_FIELDS.get(key)
        if not field:
            raise QueryError(f'Función o modificador no disponible: {key}. Usa comillas para buscarlo literalmente.')
        if not value and self.index < len(self.tokens) and self.peek() not in {'|', 'or', 'o', 'and', 'y', ')', '>'}:
            value, literal = self.consume()
            if literal and 'regex' not in flags:
                flags.extend(('case', 'accent'))
        if not value:
            raise QueryError(f'Falta el argumento de {key}.')
        if field in DEFERRED and 'regex' in flags:
            raise QueryError('Las propiedades de lectura diferida no admiten regex.')
        if field in DEFERRED_NUMERIC | {'size', 'allocated', 'name_length', 'path_length', 'mode'}:
            return self.numeric_atom(field, fold(value), f'{key} {value}')
        if field in {'modified', 'created', 'accessed'}:
            value = fold(value)
            if value == 'unknown':
                return Atom(field, 'unknown', None, f'{key} desconocida')
            comparison = re.match(r'<=|>=|!=|==|[<>=]', value)
            if comparison:
                value = value[comparison.end():]
            start, separator, end = value.partition('..')
            interval = period(start, self.now)
            other = period(end, self.now) if separator else None
            if not interval or separator and (not other or other[1] <= interval[0]) or comparison and separator:
                raise QueryError(f'Fecha inválida: {value}')
            begin, until = interval[:2]
            operation = 'range'
            if other:
                until = other[1]
            if comparison:
                begin, until = {'>': (until, None), '>=': (begin, None), '<': (None, begin),
                                '<=': (None, until), '!=': (begin, until),
                                '=': (begin, until), '==': (begin, until)}[comparison[0]]
                if comparison[0] == '!=':
                    operation = 'not_range'
            label = f'{key} · {interval[2]}' + (f' a {other[2]}' if other else '')
            return Atom(field, operation, (begin, until), label)
        if field == 'ext':
            extensions = tuple(x.lstrip('.') for x in fold(value).split(';') if x)
            if not extensions or any(not re.fullmatch(r'[a-z0-9]+(?:\.[a-z0-9]+)*', x) for x in extensions):
                raise QueryError('Lista de extensiones inválida.')
            return Atom('ext', 'in', extensions, value.upper())
        if field == 'location':
            alias = fold(value)
            return Atom('location', '=', LOCATION.get(alias, value), value)
        operation = next((item for item in reversed(flags)
                          if item in {'word', 'exact', 'prefix', 'suffix', 'regex', 'glob'}), 'contains')
        if operation == 'contains' and not flags and any(char in value for char in '*?'):
            operation = 'glob'
        return Atom(field, operation, value, f'{key}: {value}', tuple(flags))


def walk(node):
    if isinstance(node, Atom):
        yield node
    else:
        for child in node.items:
            yield from walk(child)


def intersection(atoms):
    choices = []
    kinds = set()
    for atom in atoms:
        if atom.field == 'category':
            choices.append(set(VOCAB['categories'][atom.value]['extensions']))
        elif atom.field == 'ext' and all('.' not in item for item in atom.value):
            choices.append(set(atom.value))
        elif atom.field == 'kind':
            kinds.add(atom.value)
    if len(kinds) > 1 or 'folder' in kinds and choices or choices and not set.intersection(*choices):
        raise QueryError('Filtros incompatibles de tipo o extensión.')
    for field in ('modified', 'created', 'accessed'):
        ranges = [atom.value for atom in atoms if atom.field == field and atom.operation == 'range']
        starts = [value[0] for value in ranges if value[0] is not None]
        ends = [value[1] for value in ranges if value[1] is not None]
        if starts and ends and max(starts) >= min(ends):
            raise QueryError('Filtros de fecha incompatibles.')


def parse(text, now=None):
    parser = Parser(text, now or dt.datetime.now())
    tree = parser.expression()
    atoms = tuple(walk(tree))
    deferred = tuple(atom for atom in atoms if atom.field in DEFERRED)
    if deferred and any(atom not in tree.items for atom in deferred):
        raise QueryError('Las propiedades de lectura diferida admiten condiciones directas con Y.')
    if not tree.items:
        raise QueryError('Escribe un término o un filtro de búsqueda.')
    intersection(tuple(atom for atom in tree.items if isinstance(atom, Atom)))
    def describe(node):
        if isinstance(node, Atom):
            return node.label
        if node.operator == 'not':
            return f'Excepto {describe(node.items[0])}'
        parts = list(dict.fromkeys(value for child in node.items if (value := describe(child))))
        if node.operator == 'or':
            return '(' + ' O '.join(parts) + ')'
        return ' · '.join(parts)

    labels = [summary] if (summary := describe(tree)) else []
    if not any(atom.field == 'location' for atom in atoms):
        labels.append('Todas las ubicaciones')
    if deferred:
        labels.append('Lectura local limitada')
    if parser.result_limit:
        labels.append(f'Máximo {parser.result_limit}')
    return Query(tree, parser.sort, parser.result_limit, ' · '.join(labels), deferred)


def matches(value, operation, needle, flags=()):
    case = 'case' in flags and 'nocase' not in flags[flags.index('case')+1:]
    accent = 'accent' in flags and 'noaccent' not in flags[flags.index('accent')+1:]
    left, right = (fold(text, case=case, accent=accent) for text in (value, needle))
    if operation == 'contains':
        return right in left
    if operation == 'prefix':
        return left.startswith(right)
    if operation == 'suffix':
        return left.endswith(right)
    if operation == 'exact':
        return left == right
    if operation == 'word':
        return bool(re.search(r'(?<!\w)' + re.escape(right) + r'(?!\w)', left))
    if operation == 'glob':
        return fnmatch.fnmatchcase(left, right)
    if operation == 'similar':
        from difflib import SequenceMatcher
        return any(abs(len(word) - len(right)) <= 2
                   and SequenceMatcher(None, word, right, autojunk=False).ratio() >= .8
                   for word in re.findall(r'\w+', left) if len(right) >= 5)
    raise QueryError(f'Modificador no disponible: {operation}')
