"""Optional SMB change notifications and bounded metadata reconciliation."""

import fcntl
import os
from pathlib import PurePosixPath
import re
import selectors
import shutil
import sqlite3
import subprocess
import threading
import time
from urllib.parse import unquote, urlsplit

from gi.repository import Gio, GLib

import engine
import search_metadata


NOTIFY = re.compile(r'([0-9a-fA-F]{4}) (.+)')
CONTROL = re.compile(r'[\x00-\x1f\x7f"]')
RETRY_SECONDS = 5
STEP_SECONDS = .25
INITIAL_REPASS_SECONDS = 30


def repass_minutes(settings):
    minutes = settings.get('minutes', 60) if isinstance(settings, dict) else 60
    return minutes if type(minutes) is int and 1 <= minutes <= 1440 else 60


def share_location(uri):
    url = urlsplit(uri)
    pieces = tuple(unquote(piece) for piece in url.path.strip('/').split('/'))
    if (url.scheme != 'smb' or not url.hostname or url.password is not None
            or url.query or url.fragment or not pieces
            or not re.fullmatch(r'[A-Za-z0-9.:-]+', url.hostname)
            or any(piece in {'', '.', '..'} or '/' in piece or '\\' in piece or CONTROL.search(piece)
                   for piece in pieces)):
        raise ValueError('Origen SMB inválido para la vigilancia')
    return url.hostname, url.port, pieces


def notification_parent(line):
    """Resolve the parent of a server-relative name without accepting escapes."""
    match = NOTIFY.fullmatch(line)
    if not match or int(match[1], 16) not in range(1, 6):
        return None
    pieces = tuple(match[2].replace('\\', '/').split('/'))
    if any(piece in {'', '.', '..'} or CONTROL.search(piece) for piece in pieces):
        return None
    return pieces[:-1]


def inventory(root, parts, cancellable):
    directory = Gio.File.new_for_uri(root)
    for part in parts:
        directory = directory.get_child(part)
    flags = Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS
    attributes = 'standard::name,standard::type,' + search_metadata.GIO_ATTRIBUTES
    enumerator = directory.enumerate_children(attributes, flags, cancellable)
    entries = {}
    try:
        while info := enumerator.next_file(cancellable):
            name = info.get_name()
            uri = directory.get_child(name).get_uri()
            is_link = info.has_attribute('standard::is-symlink') and info.get_is_symlink()
            is_directory = info.get_file_type() == Gio.FileType.DIRECTORY and not is_link
            extension = engine.FOLDER_EXT if is_directory else PurePosixPath(name).suffix.lower().lstrip('.')
            stamp = info.get_modification_date_time()
            entries[uri] = (name, extension, stamp.to_unix() if stamp else 0,
                            search_metadata.gio_attributes(info, is_directory))
    finally:
        enumerator.close(cancellable)
    return directory.get_uri().rstrip('/') + '/', entries


def reconcile(root, prefix, entries):
    """Commit a completed listing. A failed listing never reaches this function."""
    engine.DATA.mkdir(parents=True, exist_ok=True)
    with (engine.DATA / 'scan.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with engine.database() as conn:
            old = dict(conn.execute("""SELECT path, ext FROM files WHERE root=?
                AND path >= ? AND path < ? AND instr(substr(path, length(?) + 1), '/') = 0""",
                                    (root, prefix, prefix[:-1] + '0', prefix)))
            removed = old.keys() - entries.keys()
            replaced_directories = {path for path in old.keys() & entries.keys()
                                    if old[path] == engine.FOLDER_EXT and entries[path][1] != engine.FOLDER_EXT}
            for path in removed | replaced_directories:
                for table in ('files', 'file_meta'):
                    conn.execute(f'DELETE FROM {table} WHERE root=? AND (path=? OR (path>=? AND path<?))',
                                 (root, path, path + '/', path + '0'))
            for path, (name, extension, stamp, attributes) in entries.items():
                conn.execute(engine.UPSERT_FILE, (root, path, name, engine.normalize(name), extension, stamp))
                conn.execute(search_metadata.WRITE_META, (root, path, *attributes))
    return [(name, path not in old or old[path] != engine.FOLDER_EXT)
            for path, (name, extension, _, _) in entries.items() if extension == engine.FOLDER_EXT]


class SMBIndex:
    def __init__(self):
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name='encuentra-smb-index', daemon=True)
        self.watches = {}
        self.options = {}
        self.hints = {}
        self.repasses = {}
        self.retry_watch = {}
        self.retry_listing = {}
        self.retry_mount = {}
        self.next_repass = {}
        self.offline = set()
        self.cancellable = None

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        cancellable = self.cancellable
        if cancellable is not None:
            cancellable.cancel()
        if self.thread.is_alive():
            self.thread.join()

    def command(self, root, authentication):
        executable = shutil.which('smbclient')
        line_buffer = shutil.which('stdbuf')
        if not executable or not line_buffer:
            return None
        host, port, pieces = share_location(root)
        directory = '\\'.join(pieces[1:]) or '/'
        # smbclient's -c accepts a command list. A name containing a delimiter
        # can still be reconciled by GIO, without starting a command watcher.
        if ';' in directory or ';' in pieces[0]:
            return None
        unc_host = f'[{host}]' if ':' in host else host
        auth = ['-U', '%', '-N', '--use-kerberos=off'] if authentication == 'guest' else [
            '-N', '--use-kerberos=required']
        return [line_buffer, '-oL', executable, f'//{unc_host}/{pieces[0]}', '-m', 'SMB3',
                '-p', str(port or 445), *auth, '-c', f'notify "{directory}"']

    def load_options(self, now):
        config = engine.settings()
        settings = config.get('smb_index', {})
        if not isinstance(settings, dict):
            settings = {}
        interval = repass_minutes(settings) * 60
        if interval != getattr(self, 'interval', None):
            for root, due in self.next_repass.items():
                self.next_repass[root] = min(due, now + interval)
            self.interval = interval
        enabled = settings.get('roots', {})
        roots = {}
        due_now = set()
        wall_time = time.time()
        if isinstance(enabled, dict):
            for item in config['roots']:
                root = item.get('path', '')
                mode = enabled.get(root)
                if not root.startswith('smb://') or mode not in ('guest', 'kerberos', 'repass'):
                    continue
                if 'smb_index_after' in item:
                    deadline = item['smb_index_after']
                    if type(deadline) not in (int, float) or deadline > wall_time:
                        continue
                    due_now.add(root)
                try:
                    share_location(root)
                except ValueError:
                    continue
                roots[root] = mode
        for root in self.options.keys() | roots.keys():
            if self.options.get(root) == roots.get(root):
                continue
            self.drop_watch(root)
            self.retry_watch.pop(root, None)
            self.retry_listing.pop(root, None)
            self.retry_mount.pop(root, None)
            self.next_repass.pop(root, None)
            self.offline.discard(root)
            for tasks in (self.hints, self.repasses):
                for task in list(tasks):
                    if task[0] == root:
                        del tasks[task]
            if root in roots:
                self.next_repass[root] = now if root in due_now else now + min(self.interval, INITIAL_REPASS_SECONDS)
        self.options = roots

    def drop_watch(self, root):
        watch = self.watches.pop(root, None)
        if watch is None:
            return
        process, _ = watch
        self.selector.unregister(process.stdout)
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=.4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process.stdout.close()

    def start_watches(self, now):
        for root, mode in self.options.items():
            if mode == 'repass' or root in self.watches or now < self.retry_watch.get(root, 0):
                continue
            self.retry_watch[root] = now + RETRY_SECONDS
            args = self.command(root, mode)
            if args is None:
                continue
            try:
                process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           stdin=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                continue
            self.watches[root] = (process, b'')
            self.selector.register(process.stdout, selectors.EVENT_READ, root)

    def receive(self, root):
        process, buffered = self.watches[root]
        chunk = os.read(process.stdout.fileno(), 65536)
        if not chunk:
            self.drop_watch(root)
            following = time.monotonic() + RETRY_SECONDS
            self.retry_watch[root] = following
            # Schedule one recovery per loss of contact. The periodic pass
            # continues even when the notification client cannot authenticate.
            if root not in self.offline:
                self.next_repass[root] = min(self.next_repass[root], following)
                self.offline.add(root)
            return
        lines = (buffered + chunk).split(b'\n')
        remainder = lines.pop()
        self.watches[root] = (process, remainder if len(remainder) <= 65536 else b'')
        if len(remainder) > 65536:
            self.repasses[(root, ())] = True
        for data in lines:
            try:
                line = data.rstrip(b'\r').decode('utf-8')
            except UnicodeError:
                line = 'NOTIFY_ENUM_DIR'
            parent = notification_parent(line)
            if parent is not None:
                self.offline.discard(root)
                self.hints[(root, parent)] = False
            elif line == 'NOTIFY_ENUM_DIR' or NOTIFY.fullmatch(line):
                self.repasses[(root, ())] = True

    def list_one(self, now):
        for tasks in (self.hints, self.repasses):
            key = next((key for key in tasks if now >= self.retry_listing.get(key[0], 0)), None)
            if key is None:
                continue
            root, parts = key
            deep = tasks.pop(key)
            self.cancellable = Gio.Cancellable()
            deadline = threading.Timer(4, self.cancellable.cancel)
            deadline.daemon = True
            deadline.start()
            try:
                prefix, entries = inventory(root, parts, self.cancellable)
                if self.stop.is_set():
                    return
                directories = reconcile(root, prefix, entries)
                for name, new in directories:
                    if deep or new:
                        self.repasses[(root, (*parts, name))] = True
            except (GLib.Error, OSError, sqlite3.Error) as error:
                # Only a completed parent listing can confirm a vanished folder.
                if (parts and isinstance(error, GLib.Error)
                        and error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND)):
                    self.hints[(root, parts[:-1])] = False
                else:
                    tasks[key] = deep
                    self.retry_listing[root] = now + RETRY_SECONDS
                    if (isinstance(error, GLib.Error)
                            and error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_MOUNTED)
                            and now >= self.retry_mount.get(root, 0) and not self.stop.is_set()):
                        self.retry_mount[root] = now + 60
                        try:
                            subprocess.run(['gio', 'mount', root], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4)
                        except (OSError, subprocess.TimeoutExpired):
                            pass
            finally:
                deadline.cancel()
                self.cancellable = None
            return

    def run(self):
        with selectors.DefaultSelector() as selector:
            self.selector = selector
            try:
                next_options = 0
                while not self.stop.is_set():
                    now = time.monotonic()
                    if now >= next_options:
                        try:
                            self.load_options(now)
                        except (OSError, ValueError):
                            pass
                        next_options = now + 2
                    self.start_watches(now)
                    for root, due in self.next_repass.items():
                        if now >= due:
                            self.repasses[(root, ())] = True
                            self.next_repass[root] = now + self.interval
                    self.list_one(now)
                    for key, _ in selector.select(STEP_SECONDS):
                        self.receive(key.data)
            finally:
                for root in list(self.watches):
                    self.drop_watch(root)
