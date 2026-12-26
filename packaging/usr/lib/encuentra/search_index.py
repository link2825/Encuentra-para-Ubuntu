"""Compile validated predicates against the existing SQLite index."""

from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time

import search_metadata as metadata
from smart_search import Atom, DEFERRED, QueryError, VOCAB, fold, matches, walk


FOLDER = '/folder'
INDEX_FIELDS = {
    'name': 'f.name', 'path': 'f.path', 'parent': 'encuentra_parent(f.path)',
    'stem': 'encuentra_stem(f.name,f.ext)', 'path_length': 'length(f.path)',
    'name_length': 'length(f.name)', 'modified': 'NULLIF(f.modified,0)', 'size': 'm.size',
    'allocated': 'm.allocated', 'created': 'm.created', 'accessed': 'm.accessed',
    'owner': 'm.owner', 'mode': 'm.mode', 'symlink': 'm.symlink',
    'empty': "CASE WHEN f.ext='/folder' THEN m.empty ELSE m.size=0 END",
    'hidden': "substr(f.name,1,1)='.'",
}
XDG_KEYS = {'desktop': 'DESKTOP', 'download': 'DOWNLOAD', 'documents': 'DOCUMENTS',
            'pictures': 'PICTURES', 'music': 'MUSIC', 'videos': 'VIDEOS'}
COMPARISONS = {'=', '!=', '>', '<', '>=', '<='}
NAME_PREFIX_ROWS = 2048
MAX_PREFIX_PAGE_END = 256


@lru_cache(maxsize=16)
def xdg_root(key, home, config_home):
    """Let the installed XDG helper read its configuration without invoking a shell."""
    try:
        text = (Path(config_home) / 'user-dirs.dirs').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return None
    found = re.search(r'^XDG_' + key + r'_DIR="([^"\n]*)"$', text, flags=re.MULTILINE)
    if not found:
        return None
    value = found[1]
    if value.startswith('$HOME/'):
        value = home + value[len('$HOME'):]
    return value if value != home and Path(value).is_absolute() else None


def contained(column, value):
    path = value.rstrip('/')
    return f'({column}=? OR substr({column},1,length(?))=?)', [path or '/', path+'/', path+'/']


def location_filter(value, config):
    if value == 'all':
        return '1', []
    if value == 'smb':
        return "substr(f.path,1,6)='smb://'", []
    if value in XDG_KEYS or value == 'home' or value == 'trash' or value.startswith('/'):
        home = str(Path.home())
        xdg = os.environ.get('XDG_CONFIG_HOME', home + '/.config')
        options = config.get('search_locations', {})
        if value in XDG_KEYS:
            path = options.get(value) or xdg_root(XDG_KEYS[value], home, xdg)
        else:
            path = {'home': home, 'trash': os.environ.get('XDG_DATA_HOME', home+'/.local/share') + '/Trash/files'}.get(value, value)
        if not path:
            raise QueryError(f'No hay una ruta XDG configurada para {value}.')
        return contained('f.path', path)
    if value == 'root':
        return 'f.path=f.root', []
    roots = config.get('roots', [])
    def tags(root):
        typed = root.get('search_location', '')
        path = root.get('path', '')
        if path.startswith('google-drive://'):
            return {typed, 'drive', 'cloud'}
        if root.get('mount'):
            return {typed, 'rclone', 'cloud'}
        return {typed}
    if value == 'local':
        mounts = metadata.mount_points()
        conn_roots = [root['path'] for root in roots if root.get('path', '').startswith('/')
                      and 'rclone' not in tags(root) and not metadata.nonlocal_mount(Path(root['path']), mounts)]
        return member('f.root', conn_roots)
    providers = {'drive', 'onedrive', 'dropbox', 'cloud', 'rclone', 'usb'}
    if value not in providers:
        raise QueryError(f'Ubicación no reconocida: {value}.')
    exact = [root['path'] for root in roots if value in tags(root)]
    if not exact:
        raise QueryError(f'No hay orígenes indexados identificados como {VOCAB["locations"][value]["label"]}.')
    return member('f.root', exact)


def member(column, values):
    if not values:
        return '0', []
    return f'{column} IN (' + ','.join('?' for _ in values) + ')', list(values)


class Compiler:
    def __init__(self, conn, config, technical_file):
        self.conn, self.config, self.technical_file = conn, config, technical_file
        self.metadata = False
        self.regex = {}
        self.regex_exhausted = False
        self.regex_deadline = time.monotonic() + 0.5
        conn.create_function('encuentra_match', 4, self.text_match)
        conn.create_function('encuentra_stem', 2,
                             lambda name, ext: name if ext == FOLDER else Path(name).stem,
                             deterministic=True)
        conn.create_function('encuentra_parent', 1, lambda value: value.rpartition('/')[0] or '/')
        conn.create_function('encuentra_technical', 2, technical_file)

    def text_match(self, value, operation, needle, flags_encoded):
        if value is None:
            return None
        flags = tuple(json.loads(flags_encoded))
        if operation != 'regex':
            return matches(value, operation, needle, flags)
        if self.regex_exhausted or time.monotonic() >= self.regex_deadline:
            self.regex_exhausted = True
            return None
        try:
            return bool(self.regex[needle, flags].search(value[:4096], timeout=.01))
        except TimeoutError:
            self.regex_exhausted = True
            return None

    def visibility(self, alias):
        clauses, args = [], []
        if '_active_roots' in self.config:
            roots = self.config['_active_roots']
            # Unary + keeps SQLite on the ordered name index instead of the root index.
            criterion, parameters = member(f'+{alias}.root', roots)
            clauses.append(criterion)
            args.extend(parameters)
            # A file under two configured roots belongs to the innermost one.
            nested = [root for root in roots
                      if any(root != other and root.startswith(other.rstrip('/') + '/') for other in roots)]
            if nested:
                criterion, parameters = member('n.root', nested)
                clauses.append(f'NOT EXISTS(SELECT 1 FROM files n WHERE {criterion} AND n.path={alias}.path '
                               f'AND length(n.root)>length({alias}.root))')
                args.extend(parameters)
        for path in self.config.get('excludes', ()):
            condition, params = contained(f'{alias}.path', path)
            clauses.append(f'NOT {condition}')
            args.extend(params)
        if self.config.get('hide_technical', True):
            clauses.append(f'NOT encuentra_technical({alias}.path,{alias}.ext)')
        return clauses, args

    def compile(self, node, preserve_unknown_dates=False):
        if isinstance(node, Atom):
            return self.atom(node, preserve_unknown_dates)
        parts, args = [], []
        for item in node.items:
            part, parameters = self.compile(item, preserve_unknown_dates or node.operator == 'not')
            parts.append(part)
            args.extend(parameters)
        if node.operator == 'not':
            return f'NOT ({parts[0]})', args
        operator = ' AND ' if node.operator == 'and' else ' OR '
        return '(' + operator.join(parts) + ')' if parts else '1', args

    def atom(self, atom, preserve_unknown_dates=False):
        field, op, value = atom.field, atom.operation, atom.value
        if field in DEFERRED:
            return '1', []
        if field == 'kind':
            return ('f.ext=?' if value == 'folder' else 'f.ext<>?'), [FOLDER]
        if field == 'category':
            return member('f.ext', VOCAB['categories'][value]['extensions'])
        if field == 'ext':
            extensions = tuple(item for item in value if '.' not in item)
            clauses, args = [], []
            if extensions:
                clause, args = member('f.ext', extensions)
                clauses.append(clause)
            for ext in (item for item in value if '.' in item):
                clauses.append("lower(substr(f.name,-length(?)))=?")
                args.extend(('.' + ext, '.' + ext))
            return '(' + ' OR '.join(clauses) + ')', args
        if field == 'location':
            return self.config.get('_location_filter', location_filter)(value, self.config)
        if field == 'duplicates':
            visibility, args = self.visibility('d')
            extra = ''.join(' AND ' + criterion for criterion in visibility)
            return ("(f.ext<>'/folder' AND f.norm IN (SELECT d.norm FROM files d WHERE d.ext<>'/folder'"
                    + extra + ' GROUP BY d.norm HAVING min(d.path)<>max(d.path)))'), args
        column = INDEX_FIELDS[field]
        if 'm.' in column:
            self.metadata = True
        if op == 'range' or op == 'not_range':
            # Keep the ordinary date comparisons usable by the SQLite indexes.
            if field == 'modified' and not preserve_unknown_dates:
                column = 'f.modified'
            parts, args = [], []
            if value[0] is not None:
                parts.append(f'{column}>=?')
                args.append(value[0])
            if value[1] is not None:
                parts.append(f'{column}<?')
                args.append(value[1])
            clause = '(' + ' AND '.join(parts) + ')'
            if op == 'not_range':
                clause = 'NOT ' + clause
            return (f'(CASE WHEN f.modified=0 THEN NULL ELSE {clause} END)' if field == 'modified' and op == 'not_range'
                    else f'({clause} AND f.modified<>0)' if field == 'modified' and not preserve_unknown_dates else clause), args
        if op == 'unknown':
            return f'{column} IS NULL', []
        if op == 'quality' and field == 'size':
            limits = dict(VOCAB['size_thresholds'])
            limits.update(self.config.get('size_thresholds', {}))
            try:
                small, medium, large, huge = (int(limits[k]) for k in ('small', 'medium', 'large', 'huge'))
            except (TypeError, ValueError):
                raise QueryError('Los límites de tamaño deben expresarse en bytes enteros.') from None
            if not 0 < small < medium < large < huge < 2**63:
                raise QueryError('Los límites de tamaño deben ser crecientes y positivos.')
            bounds = {'small': (1, small), 'medium': (small, medium), 'large': (medium, huge), 'heavy': (large, huge), 'huge': (huge, None)}
            low, high = bounds[value]
            return (f'{column}>=?' if high is None else f'({column}>=? AND {column}<?)'), (
                [low] if high is None else [low, high])
        if op == 'quality' and field == 'empty':
            return f'({column})=1', []
        if op in COMPARISONS:
            return f'({column}){op}?', [value]
        if op == 'closed_range':
            return f'{column} BETWEEN ? AND ?', list(value)
        if op == 'synonyms':
            synonyms = tuple(dict.fromkeys(fold(word) for word in value))
            return '(' + ' OR '.join('instr(f.norm,?)>0' for _ in synonyms) + ')', list(synonyms)
        if field == 'name' and op == 'contains' and not atom.flags:
            return 'instr(f.norm,?)>0', [fold(value)]
        if op == 'regex':
            try:
                import regex
            except ImportError:
                raise QueryError('Las expresiones regulares requieren python3-regex.') from None
            if len(value) > 200:
                raise QueryError('La expresión regular admite hasta 200 caracteres.')
            try:
                self.regex[value, atom.flags] = regex.compile(value, 0 if 'case' in atom.flags else regex.IGNORECASE)
            except regex.error as exc:
                raise QueryError(f'Expresión regular inválida: {exc}') from None
        return f'encuentra_match({column},?,?,?)', [op, value, json.dumps(atom.flags)]


def requires_index_metadata(query):
    return query.order.startswith('size') or any(
        'm.' in INDEX_FIELDS.get(atom.field, '') for atom in walk(query.tree)
    )


def search(conn, config, query, limit, offset, technical_file, notices=None, cancelled=None):
    compiler = Compiler(conn, config, technical_file)
    predicate, args = compiler.compile(query.tree)
    visible, visible_args = compiler.visibility('f')
    where = ' AND '.join([predicate, *visible])
    limit = min(limit, max(0, query.limit - offset)) if query.limit is not None else limit
    order, _, direction = query.order.partition('-')
    column = {'name': 'f.norm', 'modified': 'f.modified', 'size': 'm.size', 'type': 'f.ext'}[order]
    statement = 'SELECT f.path,f.name,f.modified,f.ext,f.root FROM files f'
    if compiler.metadata or order == 'size':
        statement += ' LEFT JOIN file_meta m ON m.root=f.root AND m.path=f.path'
    filters = list(query.deferred)
    if filters:
        fields = {atom.field for atom in filters}
        exts = {extension for extension, available in metadata.SUPPORTED_METADATA.items()
                if fields <= available}
        if not exts:
            raise QueryError('No hay un proveedor local compatible con esa combinación de propiedades.')
        extension_sql, extension_args = member('f.ext', sorted(exts))
        where += ' AND ' + extension_sql
        args = [*args, *visible_args, *extension_args]
        row_limit, row_offset = metadata.MAX_CANDIDATES + 1, 0
    else:
        args += visible_args
        row_limit, row_offset = limit, offset
    suffix = ' DESC' if direction == 'desc' else ' ASC'
    order_by = column + suffix + ',f.path,f.root'
    if order == 'name':
        order_by = "(f.ext='/folder') DESC," + order_by
    selection = ' WHERE ' + where + ' ORDER BY ' + order_by + ' LIMIT ? OFFSET ?'
    parameters = [*args, row_limit, row_offset]
    if cancelled is not None:
        conn.set_progress_handler(cancelled, 2000)
    try:
        rows = None
        if (query.order == 'name' and not filters and 0 < row_limit
                and row_limit + row_offset <= MAX_PREFIX_PAGE_END
                and query.tree.operator == 'and' and len(query.tree.items) == 1
                and isinstance(atom := query.tree.items[0], Atom)
                and atom.field in {'category', 'ext'}):
            extensions = (VOCAB['categories'][atom.value]['extensions']
                          if atom.field == 'category' else atom.value)
            if all('.' not in extension for extension in extensions):
                # Skip the prefix on sparse extensions. This check reads at most
                # the requested page end from the covering extension index.
                ext_test, ext_args = member('ext', extensions)
                page_end = row_limit + row_offset
                enough = conn.execute(
                    'SELECT 1 FROM files WHERE ' + ext_test + ' LIMIT 1 OFFSET ?',
                    [*ext_args, page_end - 1],
                ).fetchone()
                if enough:
                    # A full page from the existing name index is the same page
                    # as the full, ordered query. Visibility still applies.
                    prefix = (
                        "SELECT path,name,modified,ext,root,norm FROM files INDEXED BY files_smart_name "
                        "ORDER BY (ext='/folder') DESC,norm,path,root LIMIT ?"
                    )
                    candidate = 'SELECT f.path,f.name,f.modified,f.ext,f.root FROM (' + prefix + ') f'
                    rows = conn.execute(candidate + selection, [NAME_PREFIX_ROWS, *parameters]).fetchall()
                    if len(rows) < row_limit:
                        rows = None
        if rows is None:
            rows = conn.execute(statement + selection, parameters).fetchall()
    except sqlite3.OperationalError:
        if cancelled is not None and cancelled():
            return []
        raise
    finally:
        if cancelled is not None:
            conn.set_progress_handler(None, 0)
    flags = notices if notices is not None else []
    if compiler.regex_exhausted:
        flags.append('La expresión regular superó el límite de tiempo; resultados incompletos')
    if filters:
        local = config.get('_local_roots')
        if local is not None:
            rows = [row for row in rows if row[-1] in local]
        rows = read_candidates(rows, filters, flags, cancelled)[offset:offset + limit]
    elif compiler.metadata:
        flags.append('Las propiedades no indexadas quedan fuera de los resultados')
    return [(path, name, modified, True, ext == FOLDER) for path, name, modified, ext, _ in rows]


def read_candidates(rows, filters, notices, cancelled):
    fields = {atom.field for atom in filters}
    mounts = metadata.mount_points()
    found, missing = [], 0
    deadline = time.monotonic() + 3
    if len(rows) > metadata.MAX_CANDIDATES:
        notices.append(f'Se revisan hasta {metadata.MAX_CANDIDATES} candidatos; limita la búsqueda')
    for row in rows[:metadata.MAX_CANDIDATES]:
        if cancelled is not None and cancelled():
            break
        if time.monotonic() >= deadline:
            notices.append('Lectura diferida interrumpida por tiempo; resultados incompletos')
            break
        path, _, _, ext, root = row
        try:
            values = metadata.extract(root, path, ext, fields, mounts)
        except (OSError, subprocess.SubprocessError, ValueError):
            values = {}
        if any(field not in values for field in fields):
            missing += 1
            continue
        if all(metadata.test_extracted(values, atom) for atom in filters):
            found.append(row)
    if missing:
        notices.append(f'{missing} candidatos sin propiedad disponible o de origen no local')
    return found
