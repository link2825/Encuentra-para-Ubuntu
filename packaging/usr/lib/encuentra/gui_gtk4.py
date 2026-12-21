"""Encuentra GTK4/libadwaita GTK4; shares the existing SQLite index and config."""
import datetime as dt
import json
import os
import fcntl
import time
import re
import shutil
import sqlite3
import threading
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from urllib.parse import quote, unquote

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('GioUnix', '2.0')
from gi.repository import Gtk, Adw, Gio, GioUnix, GLib, Gdk, Pango
import engine
from local_monitor import LocalMonitor
from process_identity import set_process_name
from smb_index import SMBIndex, repass_minutes
from smart_search import QueryError, VOCAB
from update_client import (APP_LOCK, USER_STATE, UpdatesGroup, display_version, get_status,
                           read, ready, transaction_running, write)

def package_version():
    module = Path(__file__).resolve()
    installed = module.with_name('VERSION')
    if installed.is_file():
        return installed.read_text().strip()
    # Source execution (for example the GTK smoke test) reads the same
    # control field that the build copies into the installed package.
    control = module.parents[3] / 'DEBIAN/control'
    return next(line.removeprefix('Version: ').strip() for line in control.read_text().splitlines()
                if line.startswith('Version: '))


VERSION = package_version()
DISPLAY_VERSION = display_version(VERSION)
CSS = '''
window.encuentra {background:#211d29;color:#f6f2fa;}
window.encuentra label,
window.encuentra button,
window.encuentra image,
window.encuentra .search text {color:#f6f2fa;}
window.encuentra button {background-color:#35303f;}
window.encuentra .search {
    background-color:#241f2c;
    color:#f6f2fa;
}
window.encuentra .search placeholder {color:#c5bbd0;}
.search {
    border:2px solid #3584E4;
    border-radius:22px;
    min-height:42px;
    font-size:18px;
}
.search:focus,
.search:focus-within {
    border-color:#3584E4;
    outline-color:#3584E4;
    box-shadow:0 0 0 1px #3584E4;
}
.section {background:#35303f;border:1px solid #655a73;border-radius:15px;padding:12px;}
.section-title {font-weight:bold;font-size:15px;}
window.encuentra .result {background:transparent;border:0;box-shadow:none;}
window.encuentra .result:hover {background:#554364;}
.muted {font-size:12px;}
window.encuentra label.muted {color:#c5bbd0;}
.file-row {border:1px solid transparent;border-radius:11px;padding:8px;min-height:54px;}
.file-row:hover {background:#50435f;}
.file-row.selected {background:#315b9a;border-color:#5b92e6;}
.file-name {font-weight:700;font-size:15px;}
.metadata {font-size:12px;}
.file-row:selected, .file-row.selected {background:#31569a;}
.file-details {background:#35303f;border:1px solid #655a73;border-radius:16px;padding:18px;min-height:160px;}
.file-actions button {border-radius:12px;}
.file-menu button {min-height:34px; border-radius:7px;}
.file-menu button:hover {background:#315b9a;}
.file-row button {min-width:32px; min-height:32px; padding:4px;}
.file-row.selected {background:#2357a9; border-color:#5288e7;}
window.encuentra label.file-path {color:#8cbcff;}

'''

class Encuentra(Adw.Application):
    def __init__(self):
        super().__init__(application_id='local.encuentra.Gtk4', flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None
        self.search_cancel = threading.Event()
        self.metadata_migration = None
        self.metadata_migration_complete = False
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.store_pool = ThreadPoolExecutor(max_workers=1)
        self.store_future = None
        self.store_pending = None
        # Avoid concurrent GDaemonFile creation and finalization in GVfs metadata.
        self.remote_metadata_pool = ThreadPoolExecutor(max_workers=1)
        self.generation = 0
        self.pending = 0
        self.files = []
        self.apps = []
        self.shop = []
        self.has_more = False
        self.last_query = None
        self.loading_more = False
        self.serial = 0
        self.file_dialog = None
        self.scan_process = None
        self.scan_smb_roots = ()
        self.scan_progress_path = engine.DATA / 'gtk4-scan-progress.json'
        self.scan_ticket = None
        self.scan_feedback = None
        self.scan_fraction = None
        self.preferences_dialog = None
        self.focus_check_id = 0
        self.selected_file = None
        self.metadata_serial = 0
        self.background = False
        self.local_monitor = LocalMonitor()
        self.smb_index = SMBIndex()
        self.resume_after_update = False
        self.background_jobs = set()
        self.index_job = None
        self.index_overview = None
        self.index_coverage = engine.IndexOverview()
        self.last_index_overview = float("-inf")
        self.index_rows = {}
        self.resume_updates = False
        self.retiring = False
        self.last_activation = float('-inf')
        self.activation_in_progress = False
        self.activation_record = USER_STATE / 'activation.json'
        self.recorded_ready = False
        self.last_settings_request = (None, float('-inf'))

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self.migrate_legacy_shortcut()
        self.schedule_new_smb_roots()
        self.local_monitor.start()
        self.smb_index.start()
        GLib.timeout_add_seconds(1, self.check_background_update)

    def do_shutdown(self):
        self.local_monitor.close()
        self.smb_index.close()
        Adw.Application.do_shutdown(self)

    def do_command_line(self, command_line):
        args = command_line.get_arguments()
        if '--background' in args and not self.background:
            self.background = True
            self.hold()
        show_updates = '--updates' in args or '--news' in args
        if '--background' not in args or '--settings' in args or show_updates:
            self.activate()
            if self.window is None or self.retiring:
                return 1
            if '--settings' in args or show_updates:
                request = ('--news' in args, show_updates)
                kind, when = self.last_settings_request
                now = time.monotonic()
                if request == kind and now - when < .25 and self.preferences_dialog is not None:
                    return 0
                self.last_settings_request = (request, now)
                self.preferences(show_updates=show_updates)
                if '--news' in args:
                    if self.updates_group.state().get('available'):
                        self.updates_group.show_available()
                    else:
                        self.updates_group.show_history()
        if not self.recorded_ready:
            ready(VERSION)
            self.recorded_ready = True
        return 0

    def submit_background_job(self, function, *args, pool=None):
        executor = self.pool if pool is None else pool
        future = executor.submit(function, *args)
        self.background_jobs.add(future)
        future.add_done_callback(lambda result: GLib.idle_add(self.background_jobs.discard, result))
        return future

    def submit_metadata(self, path, directory):
        pool = self.remote_metadata_pool if engine.is_remote(path) else self.pool
        return self.submit_background_job(self.read_metadata, path, directory, pool=pool)

    def check_background_update(self):
        state = get_status()
        if (state.get('status') != 'closing' or not state.get('pending')
                or not state.get('verified') or not transaction_running()):
            return GLib.SOURCE_CONTINUE
        if self.pending or self.background_jobs or (self.file_dialog is not None):
            return GLib.SOURCE_CONTINUE
        # Retire only once the APT worker has verified the downloaded package.
        # The indexer's shared lock protects any independent index process.
        self.retiring = True
        self.resume_after_update = True
        self.resume_updates = bool(state.get('manual'))
        self.quit()
        return GLib.SOURCE_REMOVE

    def focus_search(self):
        self.entry.grab_focus()
        return GLib.SOURCE_REMOVE

    def activation_succeeded(self):
        if not self.activation_in_progress:
            return GLib.SOURCE_REMOVE
        self.activation_in_progress = False
        try:
            self.activation_record.unlink(missing_ok=True)
        except OSError:
            pass
        if self.window is not None and self.window.get_visible():
            self.focus_search()
        return GLib.SOURCE_REMOVE

    def do_activate(self):
        if self.retiring or self.activation_in_progress:
            return
        now = time.monotonic()
        if self.window is not None:
            if not self.window.get_visible() or now - self.last_activation >= .25:
                self.last_activation = now
                self.window.present()
                GLib.idle_add(self.focus_search)
            return

        previous = read(self.activation_record)
        if not isinstance(previous, dict):
            previous = {}
        stamp = time.time()
        attempts = (previous.get('attempts', 0)
                    if previous.get('version') == VERSION and 0 <= stamp - previous.get('at', 0) < 30
                    else 0)
        if attempts >= 3:
            print('Encuentra: tres aperturas fallaron. Reintenta al cabo de 30 segundos.', file=sys.stderr)
            return
        self.activation_in_progress = True
        # Leave the attempt on disk if GTK aborts before a frame is rendered.
        try:
            write(self.activation_record, {'version': VERSION, 'at': stamp, 'attempts': attempts + 1})
        except OSError:
            pass
        try:
            if Gdk.Display.get_default() is None:
                raise RuntimeError('No hay una pantalla GTK disponible')
            self.build()
            self.last_activation = now
            self.window.add_tick_callback(lambda *_: self.activation_succeeded())
            self.window.present()
            GLib.timeout_add_seconds(1, self.activation_succeeded)
        except (GLib.Error, OSError, RuntimeError) as error:
            if self.window is not None:
                self.window.destroy()
                self.window = None
            self.activation_in_progress = False
            print(f'Encuentra: no se pudo abrir la ventana: {error}', file=sys.stderr)

    def build(self):
        self.window = Adw.ApplicationWindow(application=self, title='Encuentra')
        self.window.set_icon_name('encuentra')
        self.window.connect('notify::is-active', self.on_window_active)
        self.window.set_default_size(1080, 75)
        self.window.add_css_class('encuentra')
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        main.set_margin_top(12); main.set_margin_bottom(12)
        main.set_margin_start(14); main.set_margin_end(14)
        self.toasts = Adw.ToastOverlay()
        self.toasts.set_child(main)
        self.window.set_content(self.toasts)
        header = Gtk.Box(spacing=10)
        main.append(header)
        header.append(Gtk.Label(label='⌕ Encuentra'))
        self.entry = Gtk.SearchEntry(placeholder_text='Buscar aplicaciones, archivos, ajustes y tienda…')
        self.entry.set_hexpand(True); self.entry.add_css_class('search')
        self.entry.connect('search-changed', self.changed)
        self.entry.connect('activate', self.submit)
        header.append(self.entry)
        settings = Gtk.Button(icon_name='preferences-system-symbolic', tooltip_text='Configuración')
        settings.connect('clicked', lambda *_: self.preferences())
        header.append(settings)
        help_button = Gtk.Button(icon_name='help-browser-symbolic', tooltip_text='Ayuda de búsqueda inteligente')
        help_button.connect('clicked', self.search_help)
        header.append(help_button)
        self.status = Gtk.Label(xalign=0)
        main.append(self.status)
        self.index_status = Gtk.Label(xalign=0)
        self.index_status.add_css_class('muted')
        main.append(self.index_status)
        GLib.timeout_add_seconds(2, self.poll_index)
        self.poll_index()
        self.scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        main.append(self.scroll)
        self.details = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.details.add_css_class("file-details")
        self.details.set_visible(False)
        main.append(self.details)
        self.sections = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.scroll.set_child(self.sections)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.key_pressed)
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.window.add_controller(keys)
        self.update_panel()

    def on_window_active(self, window, _pspec):
        # GTK4 can temporarily deactivate the toplevel when a native
        # context menu or a transient preferences window receives focus.
        if window.is_active():
            if self.focus_check_id:
                GLib.source_remove(self.focus_check_id)
                self.focus_check_id = 0
        elif window.get_visible() and not self.focus_check_id:
            self.focus_check_id = GLib.timeout_add(500, self.check_window_focus)

    def has_visible_popover(self, widget):
        if isinstance(widget, Gtk.Popover) and widget.get_visible():
            return True
        child = widget.get_first_child()
        while child is not None:
            if self.has_visible_popover(child):
                return True
            child = child.get_next_sibling()
        return False

    def check_window_focus(self):
        self.focus_check_id = 0
        if not self.window.get_visible() or self.window.is_active():
            return GLib.SOURCE_REMOVE
        if self.preferences_dialog is not None and self.preferences_dialog.get_visible():
            return GLib.SOURCE_REMOVE
        if self.has_visible_popover(self.window):
            return GLib.SOURCE_REMOVE
        # Do not hide on focus loss: GNOME may temporarily deactivate the
        # window during a resize or when interacting with window decorations.
        return GLib.SOURCE_REMOVE

    def key_pressed(self, controller, keyval, keycode, state):
        if keyval == Gdk.KEY_Escape:
            self.window.hide()
            return True
        if keyval in (Gdk.KEY_l, Gdk.KEY_L) and state & Gdk.ModifierType.CONTROL_MASK:
            self.entry.grab_focus()
            self.entry.select_region(0, -1)
            return True
        return False

    def update_panel(self):
        active = bool(self.entry.get_text().strip())
        self.scroll.set_visible(active)
        self.status.set_visible(active)
        self.index_status.set_visible(active)
        self.window.set_resizable(active)
        self.window.set_default_size(1080, 690 if active else 75)
        if not active:
            self.window.set_size_request(-1, -1)

    def natural(self, q):
        prefix = engine.settings().get('search_prefix', 'ia')
        return q.casefold().startswith(prefix.casefold() + ' ')

    def search_help(self, *_):
        prefix = engine.settings().get('search_prefix', 'ia')
        examples = '\n'.join(f'{prefix} {query}' for query in VOCAB['examples'])
        categories = ', '.join(group['label'] for group in VOCAB['categories'].values())
        dialog = Adw.Window(
            transient_for=self.window, modal=True, title='Búsqueda inteligente',
            default_width=550, default_height=420,
        )
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        layout.append(Adw.HeaderBar())
        documentation = Gtk.Label(
            label='Usa el prefijo inteligente para interpretar fechas, tipos, tamaños y ubicaciones.'
                  f'\n\n{examples}\n\nCategorías: {categories}\n\n'
                  'Operadores: Y, O, excepto, comillas y paréntesis. '
                  'Ejemplos avanzados: ext:doc;docx, tamaño:>2GB y orden:fecha-desc. '
                  'Las consultas de contenido y multimedia revisan una muestra local limitada.',
            xalign=0, selectable=True, wrap=True,
            margin_start=18, margin_end=18, margin_top=14, margin_bottom=14,
        )
        help_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        help_scroll.set_child(documentation)
        layout.append(help_scroll)
        dialog.set_content(layout)
        dialog.present()
        return dialog

    def changed(self, *_):
        self.search_cancel.set()
        self.search_cancel = threading.Event()
        self.generation += 1; self.serial += 1
        self.store_pending = None
        if self.pending:
            GLib.source_remove(self.pending); self.pending = 0
        q = self.entry.get_text().strip()
        self.apps = []; self.files = []; self.shop = []
        self.metadata_serial += 1
        self.selected_file = None
        self.details.set_visible(False)
        self.has_more = False; self.last_query = None
        if self.natural(q):
            prefix = engine.settings().get('search_prefix', 'ia')
            self.status.set_text('Interpretando consulta…')
            self.pending = GLib.timeout_add(450, self.dispatch, q[len(prefix)+1:].strip(), True)
        elif q:
            n = engine.normalize(q)
            self.apps = [app for app in Gio.AppInfo.get_all() if app.should_show() and n in engine.normalize((app.get_display_name() or '') + ' ' + (app.get_description() or ''))]
            self.apps.sort(key=lambda app: (not engine.normalize(app.get_display_name() or '').startswith(n), app.get_display_name() or ''))
            self.apps = self.apps[:12]
            self.pending = GLib.timeout_add(180, self.dispatch, q, False)
            if len(q) >= 3 and shutil.which('snap'):
                self.store_pending = (self.serial, q)
                self.start_store_search()
            self.status.set_text('Buscando…')
        else:
            self.status.set_text('')
        self.render(); self.update_panel()

    def start_store_search(self):
        if self.retiring or self.store_future is not None or self.store_pending is None:
            return
        serial, query = self.store_pending
        self.store_pending = None
        self.store_future = self.submit_background_job(self.find_store, query, pool=self.store_pool)
        self.store_future.add_done_callback(lambda future: GLib.idle_add(self.store_ready, serial, future))

    @staticmethod
    def find_store(q):
        try:
            result = subprocess.run(['snap', 'find', q], capture_output=True, text=True, timeout=7)
            if result.returncode:
                return []
            output = []
            for line in result.stdout.splitlines()[1:]:
                fields = line.split(None, 4)
                if len(fields) == 5:
                    output.append((fields[0], fields[4]))
            return output[:5]
        except (OSError, subprocess.TimeoutExpired):
            return []

    def store_ready(self, serial, future):
        self.store_future = None
        if not self.retiring and serial == self.serial:
            try:
                self.shop = future.result()
            except Exception:
                self.shop = []
            self.render()
        self.start_store_search()
        return GLib.SOURCE_REMOVE

    @staticmethod
    def lookup(query, natural, offset=0, cancellation=None):
        if natural:
            try:
                filters, mode = engine.interpret(query)
            except QueryError as exc:
                return [], str(exc), False
        else:
            filters, mode = ([engine.normalize(query)], [], None, None), 'Por nombre'
        notices = []
        try:
            with engine.search_database() as conn:
                rows = engine.search(conn, engine.settings(), filters, limit=101, offset=offset,
                                     notices=notices, cancelled=cancellation.is_set if cancellation else None)
        except QueryError as exc:
            return [], str(exc), False
        return rows[:100], ' · '.join([mode, *notices]), len(rows) > 100

    def dispatch(self, q, natural):
        self.pending = 0; self.generation += 1
        gen = self.generation
        self.last_query = (q, natural)
        future = self.submit_background_job(self.lookup, q, natural, 0, self.search_cancel)
        future.add_done_callback(lambda f: GLib.idle_add(self.show_results, gen, f))
        self.migrate_for_search(gen)
        return False

    def migrate_for_search(self, generation):
        if (generation != self.generation or not self.last_query or self.retiring
                or self.metadata_migration is not None or self.metadata_migration_complete):
            return GLib.SOURCE_REMOVE
        query, natural = self.last_query
        if not natural:
            return GLib.SOURCE_REMOVE
        try:
            filters, _ = engine.interpret(query)
        except QueryError:
            return GLib.SOURCE_REMOVE
        if engine.search_index.requires_index_metadata(filters):
            future = self.submit_background_job(engine.backfill_local_metadata, self.search_cancel.is_set)
            self.metadata_migration = future
            future.add_done_callback(lambda result: GLib.idle_add(self.migration_ready, generation, result))
        return GLib.SOURCE_REMOVE

    def migration_ready(self, generation, future):
        self.metadata_migration = None
        try:
            written, complete = future.result()
        except (OSError, sqlite3.Error):
            return GLib.SOURCE_REMOVE
        self.metadata_migration_complete = complete
        if generation == self.generation and self.last_query and not self.retiring:
            if complete or (written and not self.files):
                query, natural = self.last_query
                refreshed = self.submit_background_job(self.lookup, query, natural, 0, self.search_cancel)
                refreshed.add_done_callback(lambda result: GLib.idle_add(self.show_migrated_results, generation, result))
        if not complete:
            GLib.timeout_add(400, self.migrate_for_search, self.generation)
        return GLib.SOURCE_REMOVE

    def show_migrated_results(self, generation, future):
        if self.loading_more or len(self.files) > 100:
            return GLib.SOURCE_REMOVE
        return self.show_results(generation, future)

    def show_results(self, gen, future):
        if gen != self.generation:
            return False
        try:
            self.files, mode, self.has_more = future.result()
            if self.metadata_migration is not None:
                mode += ' · Completando metadatos locales'
            self.status.set_text(f'{len(self.apps)} aplicaciones · {len(self.files)} archivos mostrados' + (' · Hay más' if self.has_more else '') + ' · ' + mode)
        except Exception as exc:
            self.status.set_text(f'Error de búsqueda: {exc}')
        self.render(); self.update_panel()
        return False

    def load_more(self, *_):
        if self.loading_more or not self.has_more or not self.last_query:
            return
        self.loading_more = True
        gen = self.generation
        q, natural = self.last_query
        future = self.submit_background_job(self.lookup, q, natural, len(self.files), self.search_cancel)
        future.add_done_callback(lambda f: GLib.idle_add(self.append_results, gen, f))

    def append_results(self, gen, future):
        self.loading_more = False
        if gen != self.generation:
            return False
        try:
            batch, mode, self.has_more = future.result()
            self.files.extend(batch)
            self.status.set_text(f'{len(self.apps)} aplicaciones · {len(self.files)} archivos mostrados' + (' · Hay más' if self.has_more else '') + ' · ' + mode)
        except Exception as exc:
            self.status.set_text(str(exc))
        self.render()
        return False

    def section(self, name):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        panel.add_css_class('section')
        heading = Gtk.Label(label=name, xalign=0)
        heading.add_css_class('section-title')
        panel.append(heading)
        self.sections.append(panel)
        return panel

    def item(self, parent, title, detail, icon, callback):
        button = Gtk.Button()
        button.add_css_class('result')
        line = Gtk.Box(spacing=10)
        button.set_child(line)
        if isinstance(icon, Gio.Icon):
            img = Gtk.Image.new_from_gicon(icon)
        else:
            img = Gtk.Image.new_from_icon_name(icon)
        img.set_pixel_size(32)
        line.append(img)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_hexpand(True)
        line.append(text)
        name = Gtk.Label(label=title, xalign=0, ellipsize=3)
        text.append(name)
        if detail:
            subtitle = Gtk.Label(label=detail, xalign=0, ellipsize=3)
            subtitle.add_css_class('muted')
            text.append(subtitle)
        button.connect('clicked', lambda *_: callback())
        parent.append(button)

    def render(self):
        while child := self.sections.get_first_child():
            self.sections.remove(child)
        if not self.entry.get_text().strip():
            return
        if self.apps:
            panel = self.section(f'Aplicaciones ({len(self.apps)})')
            for app in self.apps[:10]:
                self.item(panel, app.get_display_name(), app.get_description() or '', app.get_icon() or 'application-x-executable', lambda app=app: self.launch_app(app))
        if self.shop:
            panel = self.section(f'Tienda de aplicaciones ({len(self.shop)})')
            for name, summary in self.shop:
                self.item(panel, name, summary, 'software-store', lambda name=name: self.open_store(name))
        if self.files:
            panel = self.section(f'Archivos y carpetas ({len(self.files)})')
            for path, name, modified, available, directory in self.files:
                stamp = dt.datetime.fromtimestamp(modified).strftime('%d/%m/%Y %H:%M') if modified else 'Fecha desconocida'
                detail = f'{unquote(path)} · Modificado: {stamp}' if available else 'Ubicación no disponible'
                self.file_item(panel, path, name, detail, directory, available, modified)
        if self.has_more:
            panel = self.section('Más resultados')
            button = Gtk.Button(label='Cargar 100 resultados más')
            button.connect('clicked', self.load_more)
            panel.append(button)

    @staticmethod
    def file_ref(path):
        return Gio.File.new_for_uri(path) if '://' in path else Gio.File.new_for_path(path)

    def clipboard_folder_path(self, path, directory):
        file = self.file_ref(path)
        folder = file if directory else (file.get_parent() or file)
        self.window.get_clipboard().set(folder.get_path() or folder.get_uri())
        self.toasts.add_toast(Adw.Toast(title='Ruta de la carpeta copiada'))

    def clipboard_file(self, path):
        uri = self.file_ref(path).get_uri()
        uris = Gdk.ContentProvider.new_for_bytes(
            'text/uri-list', GLib.Bytes.new((uri + '\r\n').encode()))
        nautilus = Gdk.ContentProvider.new_for_bytes(
            'x-special/gnome-copied-files', GLib.Bytes.new(('copy\n' + uri).encode()))
        provider = Gdk.ContentProvider.new_union([uris, nautilus])
        copied = self.window.get_clipboard().set_content(provider)
        message = 'Listo para pegar en Archivos' if copied else 'No se pudo copiar al portapapeles'
        self.toasts.add_toast(Adw.Toast(title=message))

    def open_location(self, path):
        try:
            file = self.file_ref(path)
            # Nautilus --select supports local paths; URI handling varies by backend.
            if file.get_path() and shutil.which('nautilus'):
                subprocess.Popen(['nautilus', '--select', file.get_path()])
            else:
                parent = file.get_parent()
                if parent is None:
                    raise ValueError('No se pudo determinar la carpeta')
                Gio.AppInfo.launch_default_for_uri(parent.get_uri(), None)
        except (GLib.Error, OSError, ValueError) as exc:
            self.status.set_text('No se pudo abrir la ubicación: ' + str(exc))

    def open_properties(self, path):
        file_manager = 'org.freedesktop.FileManager1'
        file = self.file_ref(path)
        try:
            app_info = GioUnix.DesktopAppInfo.new('org.gnome.Nautilus.desktop')
        except TypeError:
            # PyGObject raises when the nullable constructor returns NULL.
            app_info = None
        context = self.window.get_display().get_app_launch_context()
        startup_id = context.get_startup_notify_id(app_info, [file]) if app_info else None

        def finished(connection, result):
            try:
                connection.call_finish(result)
            except GLib.Error:
                if startup_id:
                    context.launch_failed(startup_id)
                self.toasts.add_toast(Adw.Toast(title='No se pudieron abrir las propiedades'))

        self.get_dbus_connection().call(
            file_manager, '/org/freedesktop/FileManager1', file_manager,
            'ShowItemProperties', GLib.Variant('(ass)', ([file.get_uri()], startup_id or '')),
            None, Gio.DBusCallFlags.NONE, -1, None, finished)

    @staticmethod
    def file_icon(name, directory, pixel_size=40):
        try:
            content_type = 'inode/directory' if directory else Gio.content_type_guess(name, None)[0]
            icon = Gio.content_type_get_icon(content_type)
            img = Gtk.Image.new_from_gicon(icon)
        except (GLib.Error, ValueError, TypeError):
            img = Gtk.Image.new_from_icon_name('folder-symbolic' if directory else 'text-x-generic-symbolic')
        img.set_pixel_size(pixel_size)
        return img

    def file_item(self, panel, path, name, detail, directory, available, modified):
        row = Gtk.Box(spacing=10)
        row.add_css_class('file-row')
        row.encuentra_path = path
        row.append(self.file_icon(name, directory, 42))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_hexpand(True)
        text.set_size_request(240, -1)
        row.append(text)
        title = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        title.add_css_class('file-name')
        text.append(title)
        subtitle = Gtk.Label(label=unquote(path) if available else 'Ubicación no disponible', xalign=0, ellipsize=Pango.EllipsizeMode.END)
        subtitle.add_css_class('muted')
        text.append(subtitle)
        row.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        size = Gtk.Label(label='…', width_chars=9, xalign=0.5)
        size.add_css_class('metadata')
        row.append(size)
        row.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        dates = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dates.set_size_request(222, -1)
        created = Gtk.Label(label='Creado: consultando…', xalign=0, ellipsize=Pango.EllipsizeMode.END)
        changed = Gtk.Label(label='Modificado: ' + (dt.datetime.fromtimestamp(modified).strftime('%d/%m/%Y %H:%M') if modified else 'No disponible'), xalign=0)
        for label in (created, changed):
            label.add_css_class('metadata')
            dates.append(label)
        row.append(dates)
        task = self.submit_metadata(path, directory)
        def update_row(future):
            if row.get_parent() is not None:
                try:
                    lines = future.result().splitlines()
                    size.set_text(lines[0].removeprefix('Tamaño: ') if lines else 'No disponible')
                    created.set_text(lines[1] if len(lines) > 1 else 'Creado: No disponible')
                except Exception:
                    pass
            return GLib.SOURCE_REMOVE
        task.add_done_callback(lambda future: GLib.idle_add(update_row, future))
        folder = Gtk.Button(icon_name='folder-open-symbolic', tooltip_text='Abrir ubicación')
        folder.connect('clicked', lambda *_: self.open_location(path))
        row.append(folder)
        menu = Gtk.Popover()
        menu.set_has_arrow(False)
        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        actions.add_css_class('file-menu')
        actions.set_margin_top(6); actions.set_margin_bottom(6)
        actions.set_margin_start(6); actions.set_margin_end(6)
        for label, icon_name, callback in (
            ('Abrir ubicación del archivo', 'folder-open-symbolic', lambda: self.open_location(path)),
            ('Copiar', 'edit-copy-symbolic', lambda: self.clipboard_file(path)),
            ('Copiar ruta de la carpeta', 'insert-link-symbolic', lambda: self.clipboard_folder_path(path, directory)),
            ('Propiedades del archivo…', 'dialog-information-symbolic', lambda: self.open_properties(path)),
        ):
            btn = Gtk.Button()
            btn.add_css_class('flat')
            content = Gtk.Box(spacing=12)
            content.append(Gtk.Image.new_from_icon_name(icon_name))
            content.append(Gtk.Label(label=label, xalign=0))
            btn.set_child(content)
            btn.connect('clicked', lambda _b, cb=callback: (menu.popdown(), cb()))
            actions.append(btn)
        menu.set_child(actions)
        more = Gtk.MenuButton(icon_name='view-more-symbolic', tooltip_text='Opciones del archivo')
        more.set_popover(menu)
        row.append(more)
        click = Gtk.GestureClick(button=0)
        def clicked(gesture, count, x, y):
            button = gesture.get_current_button()
            if button == 3:
                self.select_file(path, name, directory, toggle=False)
                menu.popup()
            elif button == 1:
                if count == 2:
                    self.open_file(path, directory)
                else:
                    self.select_file(path, name, directory)
        click.connect('pressed', clicked)
        row.add_controller(click)
        panel.append(row)

    def select_file(self, path, name, directory, toggle=True):
        if toggle and self.selected_file == path:
            self.selected_file = None
            self.metadata_serial += 1
            self.details.set_visible(False)
            for section in self._walk(self.sections):
                if isinstance(section, Gtk.Box) and 'file-row' in section.get_css_classes():
                    section.remove_css_class('selected')
            return
        self.selected_file = path
        self.metadata_serial += 1
        serial = self.metadata_serial
        while child := self.details.get_first_child():
            self.details.remove(child)
        self.details.append(self.file_icon(name, directory, 76))
        self.details.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        info.set_hexpand(True)
        self.details.append(info)
        title = Gtk.Label(label=name, xalign=0)
        title.add_css_class('section-title')
        info.append(title)
        pathline = Gtk.Box(spacing=7)
        pathline.append(Gtk.Label(label='Ubicación:', xalign=0))
        route = Gtk.Label(label=unquote(path), xalign=0, wrap=True, selectable=True)
        route.set_hexpand(True)
        route.add_css_class('file-path')
        pathline.append(route)
        copy = Gtk.Button(icon_name='edit-copy-symbolic', tooltip_text='Copiar ruta de la carpeta')
        copy.add_css_class('flat')
        copy.connect('clicked', lambda *_: self.clipboard_folder_path(path, directory))
        pathline.append(copy)
        info.append(pathline)
        meta = Gtk.Label(label='Consultando tamaño y fechas…', xalign=0, wrap=True)
        info.append(meta)
        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        actions.set_valign(Gtk.Align.CENTER)
        actions.add_css_class('file-actions')
        self.details.append(actions)
        location = Gtk.Button()
        location.set_child(Gtk.Box(spacing=8))
        location.get_child().append(Gtk.Image.new_from_icon_name('folder-open-symbolic'))
        location.get_child().append(Gtk.Label(label='Abrir ubicación'))
        location.connect('clicked', lambda *_: self.open_location(path))
        actions.append(location)
        self.details.set_visible(True)
        for section in self._walk(self.sections):
            if isinstance(section, Gtk.Box) and 'file-row' in section.get_css_classes():
                section.remove_css_class('selected')
                if getattr(section, 'encuentra_path', None) == path:
                    section.add_css_class('selected')
        future = self.submit_metadata(path, directory)
        future.add_done_callback(lambda f: GLib.idle_add(self.metadata_ready, serial, meta, f))

    @staticmethod
    def _walk(widget):
        child = widget.get_first_child()
        while child is not None:
            yield child
            yield from Encuentra._walk(child)
            child = child.get_next_sibling()

    @staticmethod
    def read_metadata(path, directory):
        cancellable = Gio.Cancellable()
        timeout = threading.Timer(8, cancellable.cancel)
        timeout.start()
        try:
            file = Encuentra.file_ref(path)
            info = file.query_info(engine.search_metadata.GIO_ATTRIBUTES, Gio.FileQueryInfoFlags.NONE, cancellable)
            engine.remember_metadata(path, directory, info)
            size = 'Carpeta' if directory else (GLib.format_size(info.get_size()) if info.has_attribute('standard::size') else 'No disponible')
            def date(key):
                if not info.has_attribute(key):
                    return 'No disponible'
                seconds = info.get_attribute_uint64(key)
                return dt.datetime.fromtimestamp(seconds).strftime('%d/%m/%Y %H:%M') if seconds else 'No disponible'
            return f'Tamaño: {size}\nCreado: {date("time::created")}\nModificado: {date("time::modified")}'
        except (GLib.Error, OSError) as exc:
            return 'Metadatos no disponibles: ' + str(exc)
        finally:
            timeout.cancel()

    def metadata_ready(self, serial, label, future):
        if serial == self.metadata_serial:
            try:
                label.set_text(future.result())
            except Exception as exc:
                label.set_text('No se pudieron consultar los metadatos: ' + str(exc))
        return GLib.SOURCE_REMOVE

    def launch_app(self, app):
        try:
            app.launch([], None)
            self.window.hide()
        except GLib.Error as exc:
            self.status.set_text(str(exc))

    def open_store(self, name):
        try:
            Gio.AppInfo.launch_default_for_uri('snap://' + quote(name, safe=''), None)
            self.window.hide()
        except GLib.Error:
            self.status.set_text('No hay un manejador de enlaces snap://')

    def open_file(self, path, directory):
        try:
            file = Gio.File.new_for_uri(path) if '://' in path else Gio.File.new_for_path(path)
            if directory:
                subprocess.Popen(['nautilus', file.get_uri()])
            else:
                Gio.AppInfo.launch_default_for_uri(file.get_uri(), None)
            self.window.hide()
        except (GLib.Error, OSError) as exc:
            self.status.set_text(str(exc))

    def submit(self, *_):
        if self.apps:
            self.launch_app(self.apps[0])
        elif self.files:
            path, name, date, available, directory = self.files[0]
            self.open_file(path, directory)

    def preferences(self, show_updates=False):
        if self.preferences_dialog is not None and self.preferences_dialog.get_visible():
            if show_updates:
                self.preferences_dialog.set_visible_page_name('updates')
            self.preferences_dialog.present()
            return
        config = engine.settings()
        dialog = Adw.PreferencesWindow(transient_for=self.window, modal=True,
                                       title=f'Configuración de Encuentra — {DISPLAY_VERSION}')
        self.preferences_dialog = dialog
        dialog.connect('close-request', self.on_preferences_closed)
        dialog.set_default_size(720, 640)
        # PreferencesWindow supplies a shared header for both pages and its search.
        header = next(widget for widget in self._walk(dialog) if isinstance(widget, Adw.HeaderBar))
        header.set_centering_policy(Adw.CenteringPolicy.LOOSE)
        version = Gtk.Label(label=f'Versión {DISPLAY_VERSION}')
        version.add_css_class('dim-label')
        header.pack_end(version)
        page = Adw.PreferencesPage(name='general', title='General', icon_name='preferences-system-symbolic')
        dialog.add(page)
        roots = Adw.PreferencesGroup(title='Carpetas indexadas', description='Ubicaciones locales y montajes SMB/GVfs')
        page.add(roots)
        for item in config['roots']:
            row = Adw.ActionRow(title=unquote(item['path']))
            remove = Gtk.Button(icon_name='user-trash-symbolic', valign=Gtk.Align.CENTER)
            def delete(_button, path=item['path'], row=row):
                latest = engine.settings()
                latest['roots'] = [r for r in latest['roots'] if r['path'] != path]
                self.save_config(latest)
                roots.remove(row)
            remove.connect('clicked', delete)
            row.add_suffix(remove)
            roots.add(row)
        add = Adw.ActionRow(title='Agregar carpeta')
        button = Gtk.Button(icon_name='list-add-symbolic', valign=Gtk.Align.CENTER)
        button.connect('clicked', lambda *_: self.select_folder(dialog, roots))
        add.add_suffix(button)
        roots.add(add)
        options = Adw.PreferencesGroup(title='Opciones')
        page.add(options)
        hide = Adw.SwitchRow(title='Ocultar archivos técnicos y .local')
        hide.set_active(config.get('hide_technical', True))
        hide.connect('notify::active', lambda row, *_: self.set_option('hide_technical', row.get_active()))
        options.add(hide)
        prefix = Adw.EntryRow(title='Prefijo de consultas inteligentes')
        prefix.set_text(config.get('search_prefix', 'ia'))
        prefix.connect('apply', lambda row: self.set_option('search_prefix', row.get_text().strip() or 'ia'))
        options.add(prefix)
        index_group = Adw.PreferencesGroup(title='Indexación')
        page.add(index_group)
        self.index_rows = {}
        for key, title in (('status', 'Estado'), ('updated', 'Última actualización'),
                           ('total', 'Total del índice'), ('local', 'Ubicaciones locales configuradas'),
                           ('remote', 'Ubicaciones remotas configuradas'), ('unknown', 'Ubicaciones sin identificar'),
                           ('removed', 'Entradas conservadas de ubicaciones retiradas'), ('pending', 'Tareas pendientes')):
            row = Adw.ActionRow(title=title, use_markup=False)
            row.set_subtitle('—')
            row.set_visible(key != 'removed')
            index_group.add(row)
            self.index_rows[key] = row
        reindex = Adw.ActionRow(title='Actualizar índice',
                                subtitle='Indexa primero las nuevas carpetas SMB pendientes, o actualiza el índice local')
        self.index_run = Gtk.Button(label='Indexar', valign=Gtk.Align.CENTER)
        self.index_run.connect('clicked', lambda *_: self.index_now())
        self.index_resume = Gtk.Button(label='Reanudar', valign=Gtk.Align.CENTER, visible=False)
        self.index_resume.connect('clicked', lambda *_: self.refresh(resume=True))
        reindex.add_suffix(self.index_run)
        reindex.add_suffix(self.index_resume)
        index_group.add(reindex)
        self.index_progress = Gtk.ProgressBar(show_text=True, visible=False)
        self.index_progress.set_ellipsize(Pango.EllipsizeMode.END)
        index_group.add(self.index_progress)
        self.show_scan_progress()
        all_roots = Adw.ActionRow(title='Actualizar todas las ubicaciones',
                                  subtitle='Incluye las carpetas remotas y retira del índice las ubicaciones eliminadas')
        self.index_all = Gtk.Button(label='Indexar todas', valign=Gtk.Align.CENTER)
        self.index_all.connect('clicked', lambda *_: self.refresh(all_roots=True))
        all_roots.add_suffix(self.index_all)
        index_group.add(all_roots)
        self.last_index_overview = float('-inf')
        self.poll_index()
        shortcuts = Adw.PreferencesGroup(title='Atajos de teclado')
        page.add(shortcuts)
        shortcut_row = Adw.ActionRow(title='Abrir Encuentra', subtitle='Haz clic en el campo y pulsa tu combinación')
        shortcut_entry = Gtk.Entry(placeholder_text='Ctrl + Espacio', hexpand=True, valign=Gtk.Align.CENTER)
        shortcut_entry.set_text(self.current_shortcut() or '<Control>space')
        shortcut_entry.set_width_chars(20)
        shortcut_entry.set_editable(False)
        shortcut_row.add_suffix(shortcut_entry)
        save_key = Gtk.Button(label='Guardar', valign=Gtk.Align.CENTER)
        save_key.add_css_class('suggested-action')
        shortcut_row.add_suffix(save_key)
        shortcuts.add(shortcut_row)
        shortcut_feedback = Adw.ActionRow(title='Estado del atajo', subtitle='Sin cambios')
        shortcuts.add(shortcut_feedback)
        save_key.set_sensitive(False)
        def validate_entry(*_args):
            accelerator = shortcut_entry.get_text().strip()
            try:
                label = self.shortcut_conflict(accelerator)
                if label:
                    shortcut_feedback.set_subtitle('Combinación ocupada por «' + label + '». Elige otra.')
                    save_key.set_sensitive(False)
                else:
                    shortcut_feedback.set_subtitle('Combinación disponible. Pulsa Guardar.')
                    save_key.set_sensitive(True)
            except (ValueError, GLib.Error) as exc:
                shortcut_feedback.set_subtitle(str(exc))
                save_key.set_sensitive(False)
        key_controller = Gtk.EventControllerKey()
        key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        def capture_key(_controller, keyval, _keycode, state):
            modifiers = state & Gtk.accelerator_get_default_mod_mask()
            if keyval == Gdk.KEY_Escape:
                shortcut_feedback.set_subtitle('Captura cancelada')
                return True
            if not modifiers or keyval in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R,
                                            Gdk.KEY_Control_L, Gdk.KEY_Control_R,
                                            Gdk.KEY_Alt_L, Gdk.KEY_Alt_R,
                                            Gdk.KEY_Super_L, Gdk.KEY_Super_R):
                return True
            key = Gdk.keyval_to_lower(keyval)
            accelerator = Gtk.accelerator_name(key, modifiers)
            shortcut_entry.set_text(accelerator)
            validate_entry()
            return True
        key_controller.connect('key-pressed', capture_key)
        shortcut_entry.add_controller(key_controller)
        shortcut_entry.connect('changed', validate_entry)
        shortcut_entry.connect('notify::has-focus', lambda entry, _pspec: shortcut_feedback.set_subtitle('Pulsa la combinación deseada') if entry.has_focus() else None)
        save_key.connect('clicked', lambda *_: self.save_shortcut(shortcut_entry.get_text().strip(), shortcut_feedback))
        validate_entry()
        shortcuts.add(Adw.ActionRow(title='Esc', subtitle='Ocultar Encuentra'))
        shortcuts.add(Adw.ActionRow(title='Intro', subtitle='Abrir el primer resultado'))
        shortcuts.add(Adw.ActionRow(title='Ctrl + L', subtitle='Enfocar la barra de búsqueda'))
        updates = Adw.PreferencesPage(name='updates', title='Actualizaciones',
                                      icon_name='system-software-update-symbolic')
        # Show the selected build's purpose in testing packages.
        if re.search(r'~test[0-9]+(?:-[0-9]+)?$', VERSION):
            notices = Adw.PreferencesGroup()
            banner = Adw.Banner(title=f'{DISPLAY_VERSION} · Canal de pruebas', revealed=True)
            notices.add(banner)
            updates.add(notices)
        self.updates_group = UpdatesGroup(VERSION)
        updates.add(self.updates_group)
        dialog.add(updates)
        if show_updates:
            dialog.set_visible_page_name('updates')
        dialog.present()

    def on_preferences_closed(self, dialog):
        self.preferences_dialog = None
        count, minutes = self.schedule_new_smb_roots()
        # Return keyboard focus to the search field after closing settings.
        if self.window.get_visible():
            self.window.present()
            GLib.idle_add(self.focus_search)
            if count:
                GLib.idle_add(self.show_smb_schedule, count, minutes)
        return False

    def schedule_new_smb_roots(self):
        config = engine.settings()
        pending = [item for item in config['roots']
                   if item.get('smb_index_pending') and item.get('smb_index_after') is None]
        minutes = repass_minutes(config.get('smb_index', {}))
        if pending:
            deadline = time.time() + minutes * 60
            for item in pending:
                item['smb_index_after'] = deadline
            self.save_config(config)
        return len(pending), minutes

    def show_smb_schedule(self, count, minutes):
        message = Adw.AlertDialog(
            heading='Carpetas pendientes de indexar',
            body=f'El repaso de las carpetas nuevas ({count}) comenzará en {minutes} min '
                 'si Encuentra sigue abierto. Pulsa «Indexar ahora» para empezar de inmediato.')
        message.add_response('wait', 'Esperar')
        message.add_response('index', 'Indexar ahora')
        message.set_default_response('wait')
        message.set_close_response('wait')
        message.set_response_appearance('index', Adw.ResponseAppearance.SUGGESTED)

        def respond(_message, response):
            if response == 'index':
                self.preferences()
                self.index_now()

        message.connect('response', respond)
        message.present(self.window)
        return GLib.SOURCE_REMOVE

    def index_now(self):
        config = engine.settings()
        now = time.time()
        pending = [item for item in config['roots'] if item.get('smb_index_pending')
                   and (item.get('smb_index_after') is None or item['smb_index_after'] > now)]
        if not pending:
            self.refresh(force=True)
            return
        if self.scan_process is not None:
            self.index_status.set_text('Hay otro recorrido activo. Las carpetas siguen pendientes.')
            return
        deadline = now + repass_minutes(config.get('smb_index', {})) * 60
        for item in pending:
            item['smb_index_after'] = deadline
        self.save_config(config)
        self.refresh(force=True, smb_roots=[item['path'] for item in pending])

    def select_folder(self, dialog, group):
        chooser = Gtk.FileDialog(title='Selecciona una carpeta')
        self.file_dialog = chooser
        chooser.select_folder(dialog, None, self.folder_selected, group)

    def folder_selected(self, chooser, result, group):
        self.file_dialog = None
        try:
            folder = chooser.select_folder_finish(result)
            uri = folder.get_uri()
            path = folder.get_path() if uri.startswith('file://') else uri
            config = engine.settings()
            if not any(r['path'] == path for r in config['roots']):
                item = {'path': path, 'mount': engine.mount_for(path) if not engine.is_remote(path) else ''}
                is_smb = path.startswith('smb://')
                if is_smb:
                    item.update(smb_index_pending=True, smb_index_after=None)
                    config.setdefault('smb_index', {}).setdefault('roots', {}).setdefault(path, 'repass')
                config['roots'].append(item)
                self.save_config(config)
                group.add(Adw.ActionRow(title=unquote(path)))
                if not is_smb:
                    self.refresh()
        except GLib.Error as exc:
            if not exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                self.status.set_text(str(exc))

    def save_config(self, config):
        engine.save(config)

    def set_option(self, key, value):
        config = engine.settings()
        config[key] = value
        self.save_config(config)

    @staticmethod
    def shortcut_settings():
        schema = Gio.SettingsSchemaSource.get_default()
        key = 'org.gnome.settings-daemon.plugins.media-keys'
        if not schema or not schema.lookup(key, True):
            return None
        return Gio.Settings.new(key)

    SHORTCUT_PATH = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/encuentra/'

    def current_shortcut(self):
        settings = self.shortcut_settings()
        if settings and self.SHORTCUT_PATH in settings.get_strv('custom-keybindings'):
            return Gio.Settings.new_with_path(
                'org.gnome.settings-daemon.plugins.media-keys.custom-keybinding',
                self.SHORTCUT_PATH).get_string('binding')
        return ''

    @staticmethod
    def shortcut_pair(accelerator):
        """Normalize accelerator strings for meaningful comparison."""
        parsed = Gtk.accelerator_parse(accelerator)
        # GTK 4 devuelve (success, keyval, modifiers); GTK 3 devolvía dos valores.
        if len(parsed) == 3:
            success, key, modifiers = parsed
            if not success:
                raise ValueError('Combinación inválida. Elige otra.')
        elif len(parsed) == 2:
            key, modifiers = parsed
        else:
            raise ValueError('Formato de combinación no reconocido.')
        if not key or not Gtk.accelerator_valid(key, modifiers):
            raise ValueError('Combinación inválida. Elige otra.')
        return Gdk.keyval_to_lower(key), modifiers

    def migrate_legacy_shortcut(self):
        settings = self.shortcut_settings()
        if settings is None:
            return
        schema = 'org.gnome.settings-daemon.plugins.media-keys.custom-keybinding'
        paths = list(settings.get_strv('custom-keybindings'))
        current = Gio.Settings.new_with_path(schema, self.SHORTCUT_PATH)
        for path in tuple(paths):
            shortcut = Gio.Settings.new_with_path(schema, path)
            if shortcut.get_string('command').strip() != '/usr/bin/busca-ai --quick':
                continue
            binding = shortcut.get_string('binding')
            if not binding:
                continue
            if path == self.SHORTCUT_PATH:
                shortcut.set_string('command', '/usr/bin/encuentra')
            elif self.SHORTCUT_PATH not in paths:
                written = (current.set_string('name', 'Encuentra')
                           and current.set_string('command', '/usr/bin/encuentra')
                           and current.set_string('binding', binding))
                if written:
                    paths[paths.index(path)] = self.SHORTCUT_PATH
            else:
                try:
                    duplicate = self.shortcut_pair(binding) == self.shortcut_pair(current.get_string('binding'))
                except ValueError:
                    continue
                if duplicate:
                    paths.remove(path)
                else:
                    shortcut.set_string('command', '/usr/bin/encuentra')
        if paths != list(settings.get_strv('custom-keybindings')):
            settings.set_strv('custom-keybindings', paths)

    def shortcut_conflict(self, accelerator):
        """Check custom and GNOME system keybindings before any write."""
        pair = self.shortcut_pair(accelerator)
        source = Gio.SettingsSchemaSource.get_default()
        if source is None:
            raise ValueError('No se pueden consultar los atajos del sistema.')
        custom_schema = 'org.gnome.settings-daemon.plugins.media-keys.custom-keybinding'
        settings = self.shortcut_settings()
        if settings is None:
            raise ValueError('GNOME no ofrece el esquema de atajos de teclado.')
        for path in settings.get_strv('custom-keybindings'):
            if path == self.SHORTCUT_PATH:
                continue
            other = Gio.Settings.new_with_path(custom_schema, path)
            binding = other.get_string('binding')
            try:
                if self.shortcut_pair(binding) == pair:
                    return other.get_string('name') or 'otro atajo personalizado'
            except ValueError:
                pass

        # GNOME represents built-in shortcuts as strings or arrays of strings.
        # Iterate installed schemas, avoiding arbitrary application settings.
        schema_ids = (
            'org.gnome.desktop.wm.keybindings',
            'org.gnome.shell.keybindings',
            'org.gnome.mutter.keybindings',
            'org.gnome.mutter.wayland.keybindings',
            'org.gnome.settings-daemon.plugins.media-keys',
        )
        for schema_id in schema_ids:
            schema = source.lookup(schema_id, True)
            if schema is None:
                continue
            instance = Gio.Settings.new(schema_id)
            for name in schema.list_keys():
                if schema_id.endswith('media-keys') and name == 'custom-keybindings':
                    continue
                value = instance.get_value(name)
                signature = value.get_type_string()
                if signature == 's':
                    bindings = [value.unpack()]
                elif signature == 'as':
                    bindings = value.unpack()
                else:
                    continue
                for binding in bindings:
                    if not binding or binding == 'disabled':
                        continue
                    try:
                        if self.shortcut_pair(binding) == pair:
                            return name.replace('-', ' ') + ' (' + schema_id + ')'
                    except ValueError:
                        continue
        return None

    def save_shortcut(self, accelerator, status_row=None):
        """Validate conflicts, persist shortcut, and verify GNOME readback."""
        try:
            key, modifiers = self.shortcut_pair(accelerator)
            conflict = self.shortcut_conflict(accelerator)
            if conflict:
                raise ValueError('Combinación ocupada por «' + conflict + '». Elige otra.')
            accelerator = Gtk.accelerator_name(key, modifiers)
            settings = self.shortcut_settings()
            schema = 'org.gnome.settings-daemon.plugins.media-keys.custom-keybinding'
            path = self.SHORTCUT_PATH
            paths = settings.get_strv('custom-keybindings')
            shortcut = Gio.Settings.new_with_path(schema, path)
            for name, value in (('name', 'Encuentra'),
                                ('command', '/usr/bin/encuentra'),
                                ('binding', accelerator)):
                if not shortcut.set_string(name, value):
                    raise RuntimeError('GNOME rechazó guardar ' + name + '.')
            if path not in paths and not settings.set_strv('custom-keybindings', [*paths, path]):
                raise RuntimeError('GNOME rechazó registrar el atajo.')
            Gio.Settings.sync()
            check = Gio.Settings.new_with_path(schema, path)
            if (path not in settings.get_strv('custom-keybindings') or
                check.get_string('binding') != accelerator or
                check.get_string('command') != '/usr/bin/encuentra'):
                raise RuntimeError('GNOME no conservó el atajo.')
            message = 'Atajo guardado: ' + Gtk.accelerator_get_label(key, modifiers)
        except (GLib.Error, RuntimeError, ValueError) as exc:
            message = 'No se pudo guardar: ' + str(exc)
        if status_row is not None:
            status_row.set_subtitle(message)

    def poll_index(self):
        if not self.retiring and self.window is not None and self.window.get_visible() and self.index_job is None:
            detailed = self.preferences_dialog is not None and time.monotonic() - self.last_index_overview >= 15
            if detailed:
                self.last_index_overview = time.monotonic()
            self.index_job = self.pool.submit(self.index_summary, detailed)
            self.index_job.add_done_callback(lambda future: GLib.idle_add(self.show_index_summary, future))
        return GLib.SOURCE_CONTINUE

    def show_index_summary(self, future):
        self.index_job = None
        try:
            status, running, overview, pending = future.result()
            self.index_status.set_text(status)
            if overview is not None:
                self.index_overview = overview
            if self.preferences_dialog is not None and self.index_rows:
                self.index_rows['status'].set_subtitle(status)
                self.index_rows['pending'].set_subtitle(f'{pending} raíces locales pendientes' if pending else 'Sin recorridos locales pendientes')
                running = running or self.scan_process is not None
                self.index_run.set_sensitive(not running and not pending)
                self.index_all.set_sensitive(not running and not pending)
                self.index_resume.set_visible(bool(pending))
                self.index_resume.set_sensitive(not running)
                if self.index_overview is not None:
                    self.show_index_coverage(self.index_overview, pending)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.index_status.set_text(f'Índice: no se pudo consultar el estado ({error})')
        return GLib.SOURCE_REMOVE

    def show_index_coverage(self, overview, pending):
        groups = overview['groups']
        total = tuple(sum(values[index] for values in groups.values()) for index in range(3))
        self.index_rows['removed'].set_visible('removed' in groups)
        for key, (files, folders, covered) in ({'total': total} | {
                name: groups.get(name, (0, 0, 0)) for name in ('local', 'remote', 'unknown', 'removed')}).items():
            coverage = f'{covered / files:.1%}' if files else '—'
            self.index_rows[key].set_subtitle(
                f'{files:,} archivos · {folders:,} carpetas · {covered:,} con metadatos ({coverage})')
        updated = overview['updated']
        when = dt.datetime.fromtimestamp(updated).strftime('%d/%m/%Y %H:%M') if updated else 'Sin actualización completa'
        self.index_rows['updated'].set_subtitle(when)
        notes = [f'{pending} raíces locales por recorrer'] if pending else []
        if overview['incomplete']:
            notes.append(f"{overview['incomplete']} raíces con recorrido parcial")
        migration = overview['migration']
        if migration:
            row, complete = migration
            notes.append('Metadatos heredados: recorrido completado' if complete else
                         f'Metadatos heredados: punto de reanudación {row:,}. Continúa al buscar por atributos.')
        self.index_rows['pending'].set_subtitle(' · '.join(notes) if notes else 'Sin tareas registradas')

    def index_summary(self, detailed=False):
        running = False
        lock_path = engine.DATA / 'scan.lock'
        if lock_path.exists():
            with lock_path.open() as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    running = True
        if running:
            data = read(self.scan_progress_path)
            folder = unquote(data.get('folder') or data.get('path') or '')
            status = (f'Indexando: {data.get("done", 0)}/{data.get("total", 0)} raíces · '
                      f'{folder[-55:]} · {data.get("files", 0)} elementos') if data else 'Indexando…'
        else:
            status = 'Índice disponible' if (engine.DATA / 'files.db').is_file() else 'Sin indexación registrada'
        pending = len((engine.pending_local_roots() or {}).get('roots', ()))
        return status, running, self.index_coverage.read() if detailed else None, pending

    def show_scan_progress(self):
        if self.preferences_dialog is None or not hasattr(self, 'index_progress'):
            return
        bar = self.index_progress
        bar.set_visible(self.scan_feedback is not None)
        bar.set_text(self.scan_feedback)
        if self.scan_fraction is None:
            bar.pulse()
        else:
            bar.set_fraction(self.scan_fraction)

    def poll_manual_scan(self):
        if self.scan_process is None:
            return GLib.SOURCE_REMOVE
        data = read(self.scan_progress_path)
        if data.get('ticket') != self.scan_ticket:
            data = {}
        exit_code = self.scan_process.poll()
        if exit_code is None:
            total = data.get('total', 0)
            done = data.get('done', 0)
            if total:
                self.scan_fraction = done / total if done else None
                self.scan_feedback = f'{done}/{total} ubicaciones recorridas · {data.get("files", 0):,} elementos en la actual'
            self.show_scan_progress()
            return GLib.SOURCE_CONTINUE

        self.scan_process = None
        if self.scan_smb_roots and not exit_code and data.get('finished') and not data['partial']:
            config = engine.settings()
            for item in config['roots']:
                if item['path'] in self.scan_smb_roots:
                    item.pop('smb_index_pending', None)
            self.save_config(config)
        self.last_index_overview = float('-inf')
        if exit_code or not data.get('finished'):
            self.scan_fraction = 0
            self.scan_feedback = ('Hay otro recorrido activo. Vuelve a intentarlo.' if exit_code == 2
                                  else 'No se pudo terminar el recorrido.')
        elif not data['done']:
            self.scan_fraction = 0
            self.scan_feedback = 'Sin ubicaciones pendientes de recorrer.'
        else:
            self.scan_fraction = 1
            partial = data['partial']
            self.scan_feedback = (f'Recorrido parcial · {partial} de {data["done"]} ubicaciones con errores'
                                  if partial else f'Recorrido terminado · {data["done"]} ubicaciones')
        self.show_scan_progress()
        self.poll_index()
        return GLib.SOURCE_REMOVE

    def refresh(self, resume=False, all_roots=False, force=False, smb_roots=()):
        if self.scan_process is not None:
            return
        try:
            self.scan_ticket = uuid.uuid4().hex
            self.scan_feedback = 'Preparando recorrido…'
            self.scan_fraction = None
            self.index_status.set_text(self.scan_feedback)
            action = '--index' if all_roots else '--resume-index-local' if resume else '--index-local'
            if smb_roots:
                action = '--index'
            args = [sys.executable, __file__, action, f'--scan-ticket={self.scan_ticket}']
            args.extend(f'--index-smb-root={root}' for root in smb_roots)
            if all_roots and not smb_roots:
                args.append('--prune-retired')
            if force:
                args.append('--force')
            self.scan_process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.scan_smb_roots = smb_roots
            if self.preferences_dialog is not None and hasattr(self, 'index_run'):
                for button in (self.index_run, self.index_all, self.index_resume):
                    button.set_sensitive(False)
            GLib.timeout_add(200, self.poll_manual_scan)
        except OSError as exc:
            self.scan_fraction = 0
            self.scan_feedback = f'No se pudo iniciar el recorrido: {exc}'
            self.index_status.set_text(self.scan_feedback)
        self.show_scan_progress()


def write_progress(done, total, path, folder, files, *, ticket='', finished=False, partial=0):
    target = engine.DATA / 'gtk4-scan-progress.json'
    engine.DATA.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix('.tmp')
    tmp.write_text(json.dumps({'done': done, 'total': total, 'path': path, 'folder': folder, 'files': files,
                               'ticket': ticket, 'finished': finished, 'partial': partial}))
    tmp.replace(target)


def main():
    if os.geteuid() == 0:
        return 1
    set_process_name()
    # The GUI and every index worker hold a shared lock for their lifetime.
    try:
        lock = APP_LOCK.open()
    except OSError as error:
        print(f'Encuentra: no se pudo abrir el bloqueo de actualización: {error}', file=sys.stderr)
        return 1
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Encuentra se está actualizando. Vuelve a abrirlo al terminar.', file=sys.stderr)
            return 75
        for action in ('--index', '--index-local', '--resume-index-local'):
            if action in sys.argv:
                ticket = next((arg.partition('=')[2] for arg in sys.argv if arg.startswith('--scan-ticket=')), '')
                smb_roots = {arg.partition('=')[2] for arg in sys.argv if arg.startswith('--index-smb-root=')}

                def progress(done, total, path, folder, files):
                    write_progress(done, total, path, folder, files, ticket=ticket)

                def report(done, partial):
                    write_progress(done, done, '', '', 0, ticket=ticket, finished=True, partial=partial)

                return 0 if engine.scan(force='--force' in sys.argv, progress=progress,
                                        local_only=action != '--index', resume=action == '--resume-index-local',
                                        report=report, only_smb=smb_roots or None,
                                        prune_retired='--prune-retired' in sys.argv) else 2
        app = Encuentra()
        try:
            result = app.run(sys.argv)
        finally:
            app.pool.shutdown(wait=True)
            app.remote_metadata_pool.shutdown(wait=True)
            app.store_pool.shutdown(wait=True)
            app.index_coverage.close()
    if app.resume_after_update:
        # Replace the process after closing the GTK connection and releasing
        # the lock. The waiting process cannot block the privileged updater.
        client = str(Path(__file__).with_name('update_client.py'))
        args = [sys.executable, client, '--resume-background']
        if app.resume_updates:
            args.append('--updates')
        os.execv(sys.executable, args)
    return result


if __name__ == '__main__':
    sys.exit(main())
