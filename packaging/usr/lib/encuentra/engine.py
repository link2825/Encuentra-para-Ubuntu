"""Motor independiente de Encuentra GTK4; conserva el formato SQLite y configuración."""
import datetime as dt
import fcntl
import json
import os
import re
import sqlite3
import stat
import time
import unicodedata
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import unquote

import search_index
import search_metadata
import smart_search

DATA = Path(os.environ.get('XDG_DATA_HOME', str(Path.home()/'.local/share'))) / 'busca-ai'
CONFIG = DATA/'config.json'
FOLDER_EXT = '/folder'
UPSERT_FILE = '''INSERT INTO files(root,path,name,norm,ext,modified) VALUES(?,?,?,?,?,?)
    ON CONFLICT(root,path) DO UPDATE SET
    name=excluded.name,norm=excluded.norm,ext=excluded.ext,modified=excluded.modified'''
TYPES = {'pdf':['pdf'], 'word':['doc','docx','odt'], 'excel':['xls','xlsx','xlsm','ods','csv'],
         'imagenes':['jpg','jpeg','png','webp','heic'], 'video':['mp4','mkv','avi','mov'],
         'audio':['mp3','wav','ogg','flac'], 'zip':['zip','rar','7z','tar','gz'],
         'powerpoint':['ppt','pptx','odp'], 'iso':['iso'], 'sql':['sql'], 'txt':['txt']}

def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFD',str(value).casefold()) if not unicodedata.combining(c))

def settings():
    data=json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    for key,value in [('roots',[]),('excludes',[]),('model',''),('minutes',30),('search_prefix','ia'),('hide_technical',True),('store_search',False)]:
        data.setdefault(key,value)
    return data

def save(config):
    DATA.mkdir(parents=True,exist_ok=True)
    temp=CONFIG.with_suffix('.tmp');temp.write_text(json.dumps(config,ensure_ascii=False,indent=2));temp.replace(CONFIG)

def mount_for(path):
    try:
        with open('/proc/self/mountinfo') as f:
            mounts=[line.split(' - ')[0].split()[4].replace('\\040',' ') for line in f if ' - fuse.rclone ' in line]
        return next((m for m in sorted(mounts,key=len,reverse=True) if Path(path).is_relative_to(m)), '')
    except (OSError,ValueError):return ''

def is_remote(path):return path.startswith(('smb://','google-drive://'))

INDEX_SCHEMA_VERSION = 1


def index_schema_current(conn):
    return conn.execute('PRAGMA user_version').fetchone()[0] >= INDEX_SCHEMA_VERSION


@contextmanager
def database():
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATA / 'files.db', timeout=15)) as conn, conn:
        if not index_schema_current(conn):
            conn.execute('PRAGMA journal_mode=WAL')
            conn.executescript("""BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS files(root TEXT,path TEXT,name TEXT,norm TEXT,ext TEXT,modified REAL);
                CREATE UNIQUE INDEX IF NOT EXISTS files_root_path ON files(root,path);
                CREATE INDEX IF NOT EXISTS files_date ON files(modified DESC);
                CREATE TABLE IF NOT EXISTS scans(root TEXT PRIMARY KEY,updated REAL,status TEXT);
                """ + search_metadata.INDEX_SCHEMA + f"""
                PRAGMA user_version={INDEX_SCHEMA_VERSION};
                COMMIT;
            """)
        yield conn


@contextmanager
def search_database():
    path = DATA / 'files.db'
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=15)) as conn:
            if index_schema_current(conn):
                yield conn
                return
    with database():
        pass
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=15)) as conn:
        yield conn


def local_filters(query,today=None):
    today=today or dt.date.today(); q=normalize(query)
    extensions=[]
    for key,values in TYPES.items():
        if re.search(r'\b'+key+r'\b',q):
            extensions.extend(values);q=re.sub(r'\b'+key+r'\b',' ',q)
    start=end=None
    m=re.search(r'\b(?:ultimos?|hace)\s+(\d+)\s+dias?\b',q)
    if m:
        start=today-dt.timedelta(days=int(m.group(1)));end=today+dt.timedelta(days=1);q=q.replace(m.group(0),' ')
    elif re.search(r'\bhoy\b',q):
        start=today;end=today+dt.timedelta(days=1);q=re.sub(r'\bhoy\b',' ',q)
    elif re.search(r'\bayer\b',q):
        start=today-dt.timedelta(days=1);end=today;q=re.sub(r'\bayer\b',' ',q)
    stop={'de','del','el','la','los','las','en','por','que','con','y','a','un','una','busca','buscar','dame','muestra','todos','todas','solo','mis'}
    terms=[t for t in re.findall(r'[\w.-]+',q) if t not in stop]
    return terms,sorted(set(extensions)),start,end

def interpret(query,model=''):
    result = smart_search.parse(query)
    return result, result.summary

def technical_file(path,ext):
    p=unquote(path).replace('\\','/').casefold()
    return any(x in p.split('/') for x in ('.local','__pycache__','.cache','.git')) or p.startswith(('/usr/','/etc/','/proc/','/sys/','/dev/','/var/'))

def search(conn, config, filters, limit=100, offset=0, order='name', kind='all', *,
           notices=None, cancelled=None):
    if isinstance(filters, smart_search.Query):
        return search_index.search(conn, config, filters, limit, offset, technical_file, notices, cancelled)
    terms,extensions,begin,end=filters
    clauses=['1=1'];args=[]
    if kind=='files':clauses.append('ext<>?');args.append(FOLDER_EXT)
    if kind=='folders':clauses.append('ext=?');args.append(FOLDER_EXT)
    for t in terms:
        clauses.append('instr(norm,?)>0');args.append(normalize(t))
    if extensions:
        clauses.append('ext IN ('+','.join('?' for _ in extensions)+')');args.extend(extensions)
    if begin:clauses.append('modified>=?');args.append(dt.datetime.combine(begin,dt.time()).timestamp())
    if end:clauses.append('modified<?');args.append(dt.datetime.combine(end,dt.time()).timestamp())
    for p in config.get('excludes',[]):
        clauses.append('path NOT LIKE ?');args.append(p.rstrip('/')+'/%')
    if config.get('hide_technical',True):
        conn.create_function('encuentra_technical',2,technical_file)
        clauses.append('NOT encuentra_technical(path,ext)')
    sort={'name':'ORDER BY (ext=?) DESC,norm ASC','newest':'ORDER BY modified DESC','oldest':'ORDER BY modified ASC'}.get(order,'ORDER BY modified DESC')
    if order=='name':args.append(FOLDER_EXT)
    rows=conn.execute('SELECT path,name,modified,ext FROM files WHERE '+' AND '.join(clauses)+' '+sort+' LIMIT ? OFFSET ?',args+[limit,offset]).fetchall()
    return [(p,n,m,True,e==FOLDER_EXT) for p,n,m,e in rows]

def backfill_local_metadata(cancelled=lambda: False, *, batch_size=256, duration=2.0):
    """Resume an old index in small, atomic batches without enumerating remote roots."""
    deadline = time.monotonic() + duration
    written = 0
    DATA.mkdir(parents=True, exist_ok=True)
    inventory = search_metadata.LocalIndexStat(search_metadata.mount_points())
    try:
        with (DATA/'metadata-migration.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0, False
            with database() as conn:
                conn.execute('PRAGMA busy_timeout=350')
                state = conn.execute('SELECT last_row,complete FROM file_meta_migration WHERE id=1').fetchone()
                cursor, complete = state or (0, False)
                # TEST3 may have passed over NTFS/FUSE rows even when its checkpoint is complete.
                ntfs = {str(path) for path, kind in inventory.mounts.items() if kind == 'ntfs-fuse'}
                if ntfs:
                    conn.execute('CREATE TABLE IF NOT EXISTS file_meta_ntfs(mount TEXT PRIMARY KEY)')
                    known = {row[0] for row in conn.execute('SELECT mount FROM file_meta_ntfs')}
                    if ntfs - known:
                        with conn:
                            conn.executemany('INSERT INTO file_meta_ntfs VALUES(?)', [(path,) for path in ntfs - known])
                            conn.execute('INSERT OR REPLACE INTO file_meta_migration VALUES(1,0,0)')
                        cursor, complete = 0, False
                if complete:
                    return 0, True
                while not cancelled() and time.monotonic() < deadline:
                    rows = conn.execute("""
                        SELECT f.rowid,f.root,f.path,f.ext,f.modified,m.size,m.empty,m.accessed
                        FROM files f LEFT JOIN file_meta m USING(root,path)
                        WHERE f.rowid>? ORDER BY f.rowid LIMIT ?
                    """, (cursor, batch_size)).fetchall()
                    batch = []
                    for rowid, root, path, ext, modified, size, empty, accessed in rows:
                        if cancelled():
                            break
                        directory = ext == FOLDER_EXT
                        if (empty if directory else size) is None or accessed is None:
                            attrs = inventory.attributes(root, path, directory)
                            if attrs is not None:
                                batch.append((*attrs, root, path, rowid, modified))
                        cursor = rowid
                    if cancelled():
                        break
                    complete = len(rows) < batch_size
                    # The scan can replace or delete rows while filesystem I/O is
                    # in progress. Check row identity inside the write transaction.
                    with conn:
                        conn.executemany(search_metadata.MERGE_META + 'AND rowid=? AND modified IS ?'
                                         + search_metadata.FILL_FIELDS, batch)
                        conn.execute('INSERT OR REPLACE INTO file_meta_migration VALUES (1,?,?)',
                                     (cursor, complete))
                    written += len(batch)
                    if complete:
                        break
    except sqlite3.OperationalError as error:
        if (getattr(error, "sqlite_errorcode", 0) & 0xff) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise
        return written, False
    finally:
        inventory.close()
    return written, complete


def remember_metadata(path, directory, info):
    """Reuse the metadata already requested for one visible result."""
    roots = [root['path'] for root in settings()['roots'] if root.get('path')]
    if not roots:
        return
    attributes = search_metadata.gio_attributes(info, directory)
    try:
        with closing(sqlite3.connect((DATA/'files.db').as_uri()+'?mode=rw', uri=True, timeout=0)) as conn, conn:
            conn.executemany(search_metadata.MERGE_META + search_metadata.MERGE_FIELDS,
                             [(*attributes, root, path) for root in roots])
    except sqlite3.OperationalError:
        # A busy or legacy index must not hide the result's live metadata.
        pass



def root_kind(path, mounts):
    if is_remote(path):
        return 'remote'
    target = Path(path)
    if not target.is_absolute():
        return 'unknown'
    types = [mounts[parent] for parent in (target, *target.parents) if parent in mounts]
    remote_fuse = {'fuse.sshfs', 'fuse.rclone', 'fuse.gvfsd-fuse', 'fuse.davfs', 'fuse.glusterfs'}
    if any(kind in remote_fuse or kind in search_metadata.REMOTE_FILESYSTEMS - {'fuseblk'} for kind in types):
        return 'remote'
    if types and all(kind in search_metadata.LOCAL_FILESYSTEMS for kind in types):
        return 'local'
    return 'unknown'


class IndexOverview:
    """Cache coverage using data_version on one read-only SQLite connection."""

    def __init__(self):
        self.conn = None
        self.identity = None
        self.snapshot = None
        self.overview = None

    def close(self):
        if self.conn is not None:
            self.conn.close()
        self.conn = self.identity = self.snapshot = self.overview = None

    def read(self):
        path = DATA / 'files.db'
        try:
            details = path.stat()
        except FileNotFoundError:
            self.close()
            return summarize_index()
        identity = (path, details.st_dev, details.st_ino)
        if identity != self.identity:
            self.close()
            # The GTK view permits one coverage job in flight, on any pool thread.
            self.conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True,
                                        timeout=.5, check_same_thread=False)
            self.identity = identity
        with self.conn:
            self.conn.execute('BEGIN')
            version = self.conn.execute('PRAGMA data_version').fetchone()[0]
            mounts = Path('/proc/self/mountinfo').read_bytes()
            configured_roots = {item['path'] for item in settings()['roots']}
            snapshot = (version, mounts, configured_roots)
            if snapshot != self.snapshot:
                overview = summarize_index(self.conn, configured_roots)
                self.overview = overview
                self.snapshot = snapshot
        return self.overview


def index_overview():
    """Read coverage without retaining a connection for one-shot callers."""
    cache = IndexOverview()
    try:
        return cache.read()
    finally:
        cache.close()


def summarize_index(conn=None, configured_roots=()):
    result = {'groups': {}, 'updated': None, 'incomplete': 0, 'migration': None}
    if conn is None:
        return result
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'files' not in tables:
        return result
    mounts = search_metadata.mount_points()
    metadata = (' OR '.join(f'm.{field} IS NOT NULL' for field in search_metadata.METADATA_FIELDS)
                if 'file_meta' in tables else '0')
    join = 'LEFT JOIN file_meta m USING(root,path)' if 'file_meta' in tables else ''
    rows = conn.execute(f"""
        SELECT f.root, SUM(f.ext <> ?), SUM(f.ext = ?),
               SUM(f.ext <> ? AND ({metadata}))
        FROM files f {join} GROUP BY f.root
    """, (FOLDER_EXT, FOLDER_EXT, FOLDER_EXT))
    for root, files, folders, covered in rows:
        kind = root_kind(root, mounts) if root in configured_roots else 'removed'
        group = result['groups'].setdefault(kind, [0, 0, 0])
        group[0] += files
        group[1] += folders
        group[2] += covered
    if 'scans' in tables:
        for root, updated, status in conn.execute('SELECT root, updated, status FROM scans'):
            if root not in configured_roots:
                continue
            if status == 'Actualizado':
                if updated is not None and (result['updated'] is None or updated > result['updated']):
                    result['updated'] = updated
            else:
                result['incomplete'] += 1
    if 'file_meta_migration' in tables:
        row = conn.execute('SELECT last_row,complete FROM file_meta_migration WHERE id=1').fetchone()
        if row:
            result['migration'] = (row[0], bool(row[1]))
    return result


def pending_roots_path():
    return DATA / 'gtk4-local-scan.json'


def pending_local_roots():
    try:
        plan = json.loads(pending_roots_path().read_text())
        if (isinstance(plan, dict) and isinstance(plan.get('roots'), list)
                and isinstance(plan.get('force'), bool)):
            return plan
    except (OSError, ValueError):
        return None


def save_pending_local_roots(roots, force):
    path = pending_roots_path()
    if not roots:
        path.unlink(missing_ok=True)
        return
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps({'roots': roots, 'force': force}))
    temp.replace(path)

def raise_walk_error(error):
    raise error


def prune_retired_roots(conn):
    try:
        config = json.loads(CONFIG.read_text())
    except FileNotFoundError:
        return
    roots = config.get('roots') if isinstance(config, dict) else None
    if not isinstance(roots, list) or any(
            not isinstance(item, dict) or not isinstance(item.get('path'), str) or not item['path']
            for item in roots):
        return
    configured = {item['path'] for item in roots}
    indexed = {root for root, in conn.execute("""
        SELECT DISTINCT root FROM files
        UNION SELECT DISTINCT root FROM file_meta
        UNION SELECT root FROM scans
    """) if root}
    retired = [(root,) for root in indexed - configured]
    for table in ('files', 'file_meta', 'scans'):
        conn.executemany(f'DELETE FROM {table} WHERE root=?', retired)


def scan(force=False, progress=None, *, local_only=False, resume=False, report=None,
         only_smb=None, prune_retired=False):
    from gi.repository import Gio
    import time
    DATA.mkdir(parents=True,exist_ok=True)
    mounts = search_metadata.mount_points()
    with (DATA/'scan.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return False
        roots = [item['path'] for item in settings()['roots']]
        if only_smb is not None:
            roots = [root for root in roots if root.startswith('smb://') and root in only_smb]
        if local_only:
            roots = [root for root in roots if root_kind(root, mounts) == 'local']
            plan = pending_local_roots() if resume else None
            if resume:
                if not plan:
                    if report:
                        report(0, 0)
                    return True
                roots = [root for root in plan['roots'] if root in roots]
                force = plan['force']
            save_pending_local_roots(roots, force)
        done = 0
        partial = 0
        skipped = 0
        remaining = roots.copy()
        with database() as conn:
            if prune_retired and not local_only and only_smb is None:
                prune_retired_roots(conn)
                conn.commit()
            for base in roots:
                count = 0
                if progress:progress(done,len(roots),base,base,count)
                previous = conn.execute('SELECT updated,status FROM scans WHERE root=?', (base,)).fetchone()
                if not force and previous and previous[1] == 'Actualizado' and time.time()-previous[0] < settings()['minutes']*60:
                    done += 1
                    skipped += 1
                    if local_only:
                        remaining.remove(base)
                        save_pending_local_roots(remaining, force)
                    continue
                conn.execute('CREATE TEMP TABLE IF NOT EXISTS seen(path TEXT PRIMARY KEY)')
                conn.execute('DELETE FROM seen')
                entry_error = None
                vacated = False
                try:
                    if is_remote(base):
                        pending=[Gio.File.new_for_uri(base)]
                        while pending:
                            folder=pending.pop()
                            enum=folder.enumerate_children('standard::name,standard::type,' + search_metadata.GIO_ATTRIBUTES,Gio.FileQueryInfoFlags.NONE,None)
                            while info:=enum.next_file(None):
                                child=folder.get_child(info.get_name());path=child.get_uri()
                                if not search_metadata.indexable(info.get_name()):continue
                                isdir=info.get_file_type()==Gio.FileType.DIRECTORY
                                name=info.get_name();mtime=info.get_modification_date_time();stamp=mtime.to_unix() if mtime else 0
                                ext=FOLDER_EXT if isdir else Path(name).suffix.lower().lstrip('.')
                                conn.execute(UPSERT_FILE,(base,path,name,normalize(name),ext,stamp))
                                conn.execute(search_metadata.WRITE_META, (base, path, *search_metadata.gio_attributes(info, isdir)))
                                conn.execute('INSERT OR IGNORE INTO seen(path) VALUES(?)',(path,));count+=1
                                if isdir:pending.append(child)
                                if count%1000==0:conn.commit()
                                if progress and count%200==0:progress(done,len(roots),base,path,count)
                            enum.close(None)
                    else:
                        for current,dirs,files in os.walk(base, onerror=raise_walk_error):
                            dirs[:] = [name for name in dirs if not name.startswith('.')]
                            if local_only:
                                for name in dirs[:]:
                                    mount = Path(current) / name
                                    if mount not in mounts or root_kind(str(mount), mounts) == 'local':
                                        continue
                                    dirs.remove(name)
                                    prefix = str(mount) + '/'
                                    # Keep any older entries below an excluded mount.
                                    conn.execute('''INSERT OR IGNORE INTO seen(path)
                                        SELECT path FROM files WHERE root=?
                                        AND (path=? OR (path>=? AND path<?))''',
                                        (base, str(mount), prefix, str(mount) + '0'))

                            for name,isdir in [(d,True) for d in dirs]+[(f,False) for f in files]:
                                path=os.path.join(current,name)
                                if not search_metadata.indexable(path):
                                    continue
                                try:
                                    try:
                                        stamp = (os.lstat(path).st_mtime if local_only else
                                                 os.path.getmtime(path))
                                    except FileNotFoundError:
                                        link = os.lstat(path)
                                        if not stat.S_ISLNK(link.st_mode):
                                            raise
                                        stamp = link.st_mtime
                                    attrs = search_metadata.local_attributes(
                                        path, isdir, not search_metadata.nonlocal_mount(Path(path), mounts))
                                except OSError as error:
                                    if entry_error is None:
                                        entry_error = error
                                    continue
                                ext=FOLDER_EXT if isdir else Path(name).suffix.lower().lstrip('.')
                                conn.execute(UPSERT_FILE,(base,path,name,normalize(name),ext,stamp))
                                conn.execute(search_metadata.WRITE_META, (base, path, *attrs))
                                conn.execute('INSERT OR IGNORE INTO seen(path) VALUES(?)',(path,));count+=1
                                if count % 1000 == 0:
                                    conn.commit()
                                if progress and count % 200 == 0:
                                    progress(done, len(roots), base, current, count)
                    # An unmounted disk or rclone folder looks like an empty directory.
                    vacated = (conn.execute('SELECT 1 FROM seen').fetchone() is None and
                               conn.execute('SELECT 1 FROM files WHERE root=?', (base,)).fetchone() is not None)
                    if vacated:
                        status = 'Parcial: ubicación vacía o desmontada; se conserva el índice anterior'
                    elif entry_error is None:
                        conn.execute('DELETE FROM files WHERE root=? AND path NOT IN (SELECT path FROM seen)', (base,))
                        conn.execute('DELETE FROM file_meta WHERE root=? AND path NOT IN (SELECT path FROM seen)', (base,))
                        status = 'Actualizado'
                    else:
                        # A partial traversal cannot confirm which unseen entries were removed.
                        status = 'Parcial: ' + str(entry_error)[:160]
                except Exception as exc:
                    status='Parcial: '+str(exc)[:160]
                conn.execute('INSERT INTO scans(root,updated,status) VALUES(?,?,?) ON CONFLICT(root) DO UPDATE SET updated=excluded.updated,status=excluded.status',(base,time.time(),status))
                conn.commit()
                done += 1
                partial += status != 'Actualizado'
                if local_only and (status == 'Actualizado' or vacated and entry_error is None):
                    remaining.remove(base)
                    save_pending_local_roots(remaining, force)
                if progress:progress(done,len(roots),base,base,count)
        if report:
            report(done - skipped, partial)
    return True
