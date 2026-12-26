"""Watch indexed local directories and apply small batches to SQLite."""

import fcntl
import os
from pathlib import Path
import sqlite3
import stat
import sys
import threading

from gi.repository import Gio, GLib

import engine
import search_metadata


class LocalMonitor:
    def __init__(self):
        self.context = GLib.MainContext.new()
        self.loop = GLib.MainLoop.new(self.context, False)
        self.stop_requested = threading.Event()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.run, name='encuentra-local-monitor', daemon=True)
        self.watches = {}
        self.roots = {}
        self.root_names = {}
        self.mounts = {}
        self.pending = set()
        self.flush_source = None
        self.configuration = None

    def start(self):
        self.thread.start()

    def close(self):
        if not self.thread.is_alive():
            return
        self.stop_requested.set()
        self.schedule(0, self.loop.quit)
        self.thread.join()

    def schedule(self, milliseconds, callback):
        source = GLib.timeout_source_new(milliseconds)
        source.set_callback(lambda *_: callback())
        source.attach(self.context)
        return source

    def run(self):
        self.context.push_thread_default()
        try:
            self.refresh_watches()
            self.ready.set()
            self.schedule(5000, self.refresh_watches)
            if not self.stop_requested.is_set():
                self.loop.run()
        finally:
            for monitor in self.watches.values():
                monitor.cancel()
            self.context.pop_thread_default()

    @staticmethod
    def directory_identity(path):
        details = path.lstat()
        if stat.S_ISDIR(details.st_mode):
            return details.st_dev, details.st_ino
        return None

    def refresh_watches(self):
        try:
            config = engine.settings()
            mount_info = Path('/proc/self/mountinfo').read_bytes()
            roots = tuple(item['path'] for item in config['roots'] if item.get('path'))
            key = (roots, mount_info)
            if key != self.configuration:
                self.mounts = search_metadata.mount_points()
                self.root_names = {}
                for name in roots:
                    if engine.is_remote(name) or engine.root_kind(name, self.mounts) != 'local':
                        continue
                    self.root_names.setdefault(Path(name), name)
            local = {}
            for root in self.root_names:
                if not root.is_absolute():
                    continue
                try:
                    if any(parent.is_symlink() for parent in root.parents):
                        continue
                    identity = self.directory_identity(root)
                    if identity is not None:
                        local[root] = identity
                except OSError:
                    continue
            for root, identity in self.roots.items():
                if local.get(root) != identity:
                    self.remove_watches(root, root)
            if key == self.configuration and local == self.roots:
                return GLib.SOURCE_CONTINUE
            self.roots = local
            for root, folder in list(self.watches):
                if (root, folder) in self.watches and not self.local_path(root, folder):
                    self.remove_watches(root, folder)
            for root in local:
                if (root, root) not in self.watches:
                    for _ in self.watch_tree(root, root):
                        pass
            self.configuration = key
        except (OSError, ValueError) as error:
            print(f'Encuentra: monitor local: {error}', file=sys.stderr)
        return GLib.SOURCE_CONTINUE

    def local_path(self, root, path):
        if not path.is_relative_to(root) or path.is_relative_to(engine.DATA):
            return False
        if engine.root_kind(str(path), self.mounts) != 'local':
            return False
        # Do not follow a link in a directory path or cross a remote mount.
        return not any(parent.is_symlink() for parent in path.parents if parent.is_relative_to(root))

    def watch_tree(self, root, directory):
        folders = [directory]
        while folders and not self.stop_requested.is_set():
            folder = folders.pop()
            if not self.local_path(root, folder):
                continue
            try:
                if self.directory_identity(folder) is None:
                    continue
                key = (root, folder)
                if key not in self.watches:
                    monitor = Gio.File.new_for_path(str(folder)).monitor_directory(
                        Gio.FileMonitorFlags.WATCH_MOVES | Gio.FileMonitorFlags.WATCH_MOUNTS, None)
                    monitor.connect('changed', self.changed, root)
                    self.watches[key] = monitor
                with os.scandir(folder) as items:
                    for entry in items:
                        if not search_metadata.indexable(entry.path):
                            continue
                        child = Path(entry.path)
                        if child in self.mounts and not self.local_path(root, child):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.startswith('.'):
                                continue
                            folders.append(child)
                        yield child
            except (OSError, GLib.Error) as error:
                print(f'Encuentra: no se pudo vigilar una carpeta local: {error}', file=sys.stderr)

    def remove_watches(self, root, directory):
        for key in list(self.watches):
            if key[0] == root and key[1].is_relative_to(directory):
                self.watches.pop(key).cancel()

    def changed(self, _monitor, file, other, event, root):
        if event in (Gio.FileMonitorEvent.PRE_UNMOUNT, Gio.FileMonitorEvent.UNMOUNTED):
            self.configuration = None
        for item in (file, other):
            if item is not None and item.get_path() is not None:
                path = Path(item.get_path())
                if path != root and search_metadata.indexable(str(path)):
                    self.pending.add((root, path))
        if self.pending and self.flush_source is None:
            self.flush_source = self.schedule(150, self.flush)

    def flush(self):
        self.flush_source = None
        batch = self.pending
        self.pending = set()
        try:
            self.refresh_watches()
            engine.DATA.mkdir(parents=True, exist_ok=True)
            with (engine.DATA / 'scan.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with engine.database() as conn:
                    for root, path in sorted(batch):
                        if self.stop_requested.is_set():
                            break
                        expected = self.roots.get(root)
                        try:
                            available = expected and self.directory_identity(root) == expected
                        except OSError:
                            available = False
                        if available:
                            self.apply_path(conn, root, path)
        except (BlockingIOError, sqlite3.OperationalError) as error:
            if isinstance(error, sqlite3.Error) and (
                    getattr(error, 'sqlite_errorcode', 0) & 255
                    not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)):
                print(f'Encuentra: no se pudo actualizar el índice local: {error}', file=sys.stderr)
            elif not self.stop_requested.is_set():
                self.pending.update(batch)
                self.flush_source = self.schedule(500, self.flush)
        except OSError as error:
            print(f'Encuentra: no se pudo actualizar el índice local: {error}', file=sys.stderr)
        return GLib.SOURCE_REMOVE

    def apply_path(self, conn, root, path):
        if not self.local_path(root, path) or any(
                piece.startswith('.') for piece in path.relative_to(root).parts[:-1]):
            return
        try:
            details = path.lstat()
        except FileNotFoundError:
            prefix = str(path) + '/'
            for table in ('files', 'file_meta'):
                conn.execute(f'DELETE FROM {table} WHERE root=? AND (path=? OR (path>=? AND path<?))',
                             (self.root_names[root], str(path), prefix, str(path) + '0'))
            if (root, path) in self.watches:
                self.remove_watches(root, path)
            return
        except OSError:
            # The previous row remains searchable if a read fails transiently.
            return
        directory = stat.S_ISDIR(details.st_mode)
        if directory and path.name.startswith('.'):
            return
        self.write_path(conn, self.root_names[root], path, details, directory)
        if directory and (root, path) not in self.watches:
            for child in self.watch_tree(root, path):
                try:
                    details = child.lstat()
                except OSError:
                    continue
                self.write_path(conn, self.root_names[root], child, details, stat.S_ISDIR(details.st_mode))

    @staticmethod
    def write_path(conn, root, path, details, directory):
        extension = engine.FOLDER_EXT if directory else path.suffix.lower().lstrip('.')
        conn.execute(engine.UPSERT_FILE, (str(root), str(path), path.name, engine.normalize(path.name),
                                         extension, details.st_mtime))
        conn.execute(search_metadata.MERGE_META + search_metadata.MERGE_FIELDS,
                     (*search_metadata.stat_attributes(details, directory), str(root), str(path)))
