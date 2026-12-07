"""GTK update settings and native notifications in the graphical user session."""

from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gio, GLib, Gtk

STATE = Path('/var/lib/encuentra-updates')
USER_STATE = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'encuentra'
APP_LOCK = Path('/run/encuentra-updates/application.lock')
REPOSITORY_CONFIG = Path('/etc/encuentra/updates.json')
HOURS = (6, 12, 24, 48, 168)
MESSAGES = {
    'unconfigured': 'Repositorio de actualizaciones sin configurar',
    'disabled': 'Actualizaciones automáticas desactivadas',
    'checking': 'Buscando actualizaciones…',
    'current': 'Encuentra está actualizado',
    'available': 'Nueva versión disponible',
    'deferred': 'Actualización pendiente. Sal de Encuentra para instalarla.',
    'downloading': 'Descargando actualización…',
    'installing': 'Instalando actualización…',
    'complete': 'Actualización completada',
    'offline': 'Sin conexión a Internet o sin resolución DNS',
    'repository': 'Repositorio no disponible',
    'signature': 'Firma o integridad inválida',
    'apt_busy': 'APT está ocupado. Se volverá a intentar si hay una actualización pendiente.',
    'installation_error': 'Error de instalación',
}


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def write(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(value, handle)
            handle.flush()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def get_status():
    if not REPOSITORY_CONFIG.is_file():
        return {'status': 'unconfigured'}
    return read(STATE / 'status.json')


def notification(state):
    status = state.get('status')
    if status in ('available', 'deferred') and state.get('available'):
        version = state['available']
        detail = f'{version}. Se instalará cuando Encuentra termine su actividad.' if status == 'deferred' else version
        return f'available:{version}', 'Encuentra: nueva versión disponible', detail
    if status == 'complete':
        version = state.get('installed', '')
        return f'complete:{version}', 'Encuentra se ha actualizado correctamente', version
    if status in ('offline', 'repository', 'signature', 'installation_error'):
        return f'error:{status}', 'No se pudo actualizar Encuentra', MESSAGES[status]
    return None


def notify():
    if not read(USER_STATE / 'preferences.json').get('notifications', True):
        return True
    try:
        USER_STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
        with (USER_STATE / 'notifications.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            state = get_status()
            event = notification(state)
            history_path = USER_STATE / 'notifications.json'
            history = read(history_path)
            if state.get('status') in ('current', 'complete', 'available', 'deferred'):
                history.pop('error', None)
            if event:
                key, title, body = event
                kind = key.split(':', 1)[0]
                if history.get(kind) == key:
                    return True
                result = subprocess.run(
                    ['/usr/bin/notify-send', '--app-name=Encuentra', '--icon=encuentra',
                     '--hint=string:desktop-entry:local.encuentra.Gtk4', title, body],
                    timeout=4, check=False, capture_output=True,
                )
                if result.returncode == 0:
                    history[kind] = key
                    write(history_path, history)
            elif read(history_path) != history:
                write(history_path, history)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return True


def date(value):
    return datetime.fromtimestamp(value).astimezone().strftime('%x %H:%M %Z') if value else '—'


class UpdatesGroup(Adw.PreferencesGroup):
    def __init__(self, version, close_app):
        super().__init__(title='Actualizaciones')
        self.version = version
        self.status_rows = {}
        self.process = None
        self.feedback = ''
        self.policy = None
        for key, title in (
            ('installed', 'Versión instalada'), ('available', 'Versión disponible'),
            ('channel', 'Canal'), ('checked', 'Última comprobación'),
            ('updated', 'Última actualización'), ('status', 'Estado'),
        ):
            row = Adw.ActionRow(title=title, use_markup=False)
            self.status_rows[key] = row
            self.add(row)
        self.check = self.button('Buscar actualizaciones', lambda *_: self.invoke('check'))
        self.install = self.button('Actualizar ahora', self.request_install)
        self.quit = self.button('Salir de Encuentra', lambda *_: close_app())
        self.auto_check = Adw.SwitchRow(title='Buscar automáticamente')
        self.auto_install = Adw.SwitchRow(title='Instalar automáticamente')
        self.notifications = Adw.SwitchRow(title='Mostrar notificaciones')
        self.notifications.set_active(read(USER_STATE / 'preferences.json').get('notifications', True))
        self.notifications.connect('notify::active', self.save_notifications)
        self.frequency = Adw.ComboRow(title='Frecuencia de comprobación',
                                      model=Gtk.StringList.new([f'{h} horas' for h in HOURS]))
        for row in (self.auto_check, self.auto_install, self.notifications, self.frequency):
            self.add(row)
        self.save = self.button('Guardar preferencias del equipo', self.save_policy)
        self.refresh()
        self.connect('map', self.on_map)
        self.connect('unmap', self.on_unmap)
        self.refresh_source = 0

    def on_map(self, *_):
        self.refresh()
        self.refresh_source = GLib.timeout_add_seconds(2, self.refresh)

    def on_unmap(self, *_):
        if self.refresh_source:
            GLib.source_remove(self.refresh_source)
            self.refresh_source = 0

    def button(self, title, callback):
        button = Gtk.Button(label=title, halign=Gtk.Align.START, margin_top=8)
        button.connect('clicked', callback)
        self.add(button)
        return button

    def refresh(self):
        state = get_status()
        policy = read(STATE / 'policy.json')
        if self.policy != policy:
            self.auto_check.set_active(policy.get('automatic_check', True))
            self.auto_install.set_active(policy.get('automatic_install', True))
            self.frequency.set_selected(HOURS.index(policy.get('hours', 24)))
            self.policy = policy
        configured = REPOSITORY_CONFIG.is_file()
        status = state.get('status', 'repository' if configured else 'unconfigured')
        if state.get('installed', self.version) != self.version and status == 'complete':
            status_label = 'Pendiente de reiniciar Encuentra'
        else:
            status_label = MESSAGES.get(status, MESSAGES['repository'])
        info = {
            'installed': state.get('installed', self.version),
            'available': state.get('available') or '—',
            'channel': 'Pruebas' if state.get('channel') == 'testing' else 'Estable',
            'checked': date(state.get('checked')),
            'updated': date(state.get('updated')),
            'status': self.feedback or status_label,
        }
        for key, value in info.items():
            self.status_rows[key].set_subtitle(value)
        idle = self.process is None
        self.check.set_sensitive(configured and idle)
        self.save.set_sensitive(idle)
        self.install.set_visible(bool(state.get('available')) and status in ('available', 'deferred', 'apt_busy', 'disabled'))
        self.install.set_sensitive(idle and not state.get('pending_manual'))
        self.quit.set_visible(bool(state.get('pending')))
        return True

    def save_notifications(self, row, *_):
        try:
            write(USER_STATE / 'preferences.json', {'notifications': row.get_active()})
        except OSError:
            self.feedback = 'No se pudo guardar la preferencia de notificaciones.'
            self.refresh()

    def save_policy(self, *_):
        flags = ('on' if self.auto_check.get_active() else 'off',
                 'on' if self.auto_install.get_active() else 'off')
        self.invoke('policy', *flags, str(HOURS[self.frequency.get_selected()]))

    def request_install(self, *_):
        version = get_status().get('available')
        if version:
            self.invoke('request', version)

    def invoke(self, command, *args):
        if self.process is not None:
            return
        self.feedback = 'Guardando preferencias…' if command == 'policy' else MESSAGES['checking']
        try:
            self.process = Gio.Subprocess.new(
                ['/usr/bin/pkexec', '--disable-internal-agent',
                 '/usr/lib/encuentra/encuentra-update', command, *args],
                Gio.SubprocessFlags.NONE,
            )
            self.process.wait_async(None, self.finished)
        except GLib.Error:
            self.feedback = 'No se pudo iniciar el actualizador.'
        self.refresh()

    def finished(self, process, result):
        try:
            process.wait_finish(result)
            code = process.get_exit_status() if process.get_if_exited() else -1
            self.feedback = {
                0: '', 2: 'La versión disponible cambió. Vuelve a comprobarla.',
                75: 'Hay otra operación de actualización en curso.',
                126: 'Autenticación cancelada.', 127: 'No se concedió la autorización.',
            }.get(code, 'No se pudo completar la operación.')
        except GLib.Error:
            self.feedback = 'No se pudo completar la operación.'
        self.process = None
        self.refresh()


def resume_background():
    while get_status().get('pending'):
        time.sleep(2)
    # The terminal status can be saved just before the service unlocks.
    with APP_LOCK.open() as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
    launcher = '/usr/bin/encuentra'
    os.execv(launcher, [launcher, '--background'])


if __name__ == '__main__':
    if sys.argv[1:] == ['--resume-background']:
        resume_background()
    # XDG autostart keeps notifications available when the GUI is closed.
    loop = GLib.MainLoop()

    def poll():
        if not Path(__file__).is_file():
            loop.quit()
            return False
        return notify()

    notify()
    GLib.timeout_add_seconds(30, poll)
    loop.run()
