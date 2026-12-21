"""GTK update settings and native notifications in the graphical user session."""

from datetime import datetime
import fcntl
import json
import os
import re
import signal
import uuid
from pathlib import Path
import subprocess
import sys
import time
import tempfile

import apt_pkg
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gio, GLib, Gtk, Pango
from process_identity import set_process_name

STATE = Path('/var/lib/encuentra-updates')
USER_STATE = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'encuentra'
APP_LOCK = Path('/run/encuentra-updates/application.lock')
REPOSITORY_CONFIG = Path('/etc/encuentra/updates.json')
HELPER = '/usr/lib/encuentra/encuentra-update'
LAUNCHER = '/usr/bin/encuentra'
RELEASES = 'https://github.com/link2825/Encuentra-para-Ubuntu/releases'
ACTIVE = {'checking', 'downloading', 'verifying', 'preparing', 'closing',
          'installing', 'verifying_install', 'recovering'}
HOURS = (6, 12, 24, 48, 168)
MESSAGES = {
    'unconfigured': 'Repositorio de actualizaciones sin configurar',
    'disabled': 'Actualizaciones automáticas desactivadas',
    'checking': 'Buscando actualizaciones…',
    'current': 'Encuentra está actualizado',
    'available': 'Nueva versión disponible',
    'deferred': 'Aplazada hasta que terminen las operaciones activas.',
    'closing': 'Esperando a que termine la actividad de Encuentra…',
    'verifying': 'Verificando la autenticidad y la integridad…',
    'verifying_install': 'Verificando la instalación…',
    'preparing': 'Preparando la instalación…',
    'recovering': 'Recuperando Encuentra…',
    'recovered': 'Falló la instalación. Se restauró la versión anterior.',
    'restarting': 'Reiniciando Encuentra…',
    'changed': 'La versión disponible cambió. Vuelve a buscar actualizaciones.',
    'cancelled': 'Actualización cancelada.',
    'busy': 'Ya se está comprobando el repositorio.',
    'timeout': 'Se agotó el tiempo de espera.',
    'space': 'No hay espacio suficiente para descargar el paquete.',
    'download_error': 'No se pudo completar la descarga.',
    'verification': 'La integridad del paquete o de sus metadatos es inválida.',
    'downloading': 'Descargando actualización…',
    'installing': 'Instalando actualización…',
    'complete': 'Actualización completada',
    'offline': 'Sin conexión a Internet o sin resolución DNS',
    'repository': 'Repositorio no disponible',
    'signature': 'Firma o integridad inválida',
    'apt_busy': 'APT está ocupado. Vuelve a intentarlo cuando termine la otra operación.',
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


def display_version(version):
    candidate = re.fullmatch(r'(.+)[~-]test[0-9]+\+rc([0-9]+)(?:-[0-9]+)?', version)
    if candidate:
        return f'{candidate[1]} RC{candidate[2]}'
    return re.sub(r'[~-](test|alpha|beta|rc)([0-9]+)(?:-[0-9]+)?$',
                  lambda match: f' {match[1].upper()}{match[2]}', version)


def notification(state):
    status = state.get('status')
    if status in ('available', 'deferred') and state.get('available'):
        version = state['available']
        detail = display_version(version)
        if status == 'deferred':
            detail += '. Se instalará cuando Encuentra termine su actividad.'
        return f'available:{version}', 'Encuentra: nueva versión disponible', detail
    if status == 'complete' and launched(state):
        version = state['installed']
        body = f"{display_version(state.get('previous', '—'))} → {display_version(version)} · {date(state.get('updated'))}"
        return f'complete:{version}', 'Encuentra se ha actualizado correctamente', body
    if status in ('offline', 'repository', 'signature', 'verification', 'timeout',
                  'download_error', 'space', 'installation_error', 'recovered'):
        return f'error:{status}', 'No se pudo actualizar Encuentra', MESSAGES[status]
    return None


def notification_action(process, result):
    try:
        _, output, _ = process.communicate_utf8_finish(result)
        if process.get_successful() and output.strip() == 'notes':
            Gio.Subprocess.new([LAUNCHER, '--news'], Gio.SubprocessFlags.NONE)
    except GLib.Error:
        pass


def deliver_notification(title, body, details=False):
    command = ['/usr/bin/notify-send', '--app-name=Encuentra', '--icon=encuentra',
               '--hint=string:desktop-entry:local.encuentra.Gtk4']
    if details:
        process = Gio.Subprocess.new([*command, '--action=notes=Ver novedades', title, body],
                                     Gio.SubprocessFlags.STDOUT_PIPE)
        process.communicate_utf8_async(None, None, notification_action)
        return True
    return subprocess.run([*command, title, body], timeout=4, capture_output=True).returncode == 0


def notify():
    try:
        USER_STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
        with (USER_STATE / 'notifications.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            state = get_status()
            if state.get('status') == 'complete' and not state.get('manual'):
                reopen_if_needed(state)
            if not read(USER_STATE / 'preferences.json').get('notifications', True):
                return True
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
                policy = read(STATE / 'policy.json')
                details = kind == 'available' and not policy.get('automatic_install', True)
                if deliver_notification(title, body, details):
                    history[kind] = key
                    write(history_path, history)
            elif read(history_path) != history:
                write(history_path, history)
    except (OSError, GLib.Error, subprocess.TimeoutExpired):
        pass
    return True


def date(value):
    return datetime.fromtimestamp(value).astimezone().strftime('%x %H:%M %Z') if value else '—'


def transaction_running():
    try:
        with (STATE / 'worker.lock').open() as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def ready(version):
    try:
        write(USER_STATE / 'running.json', {'pid': os.getpid(), 'version': version,
                                            'started': int(time.time())})
    except OSError:
        pass


def launched(state):
    receipt = read(USER_STATE / 'running.json')
    if not receipt.get('pid') or receipt.get('version') != state.get('installed'):
        return False
    if receipt.get('started', 0) < state.get('updated', 0):
        return False
    try:
        return b'gui_gtk4.py' in Path(f"/proc/{int(receipt['pid'])}/cmdline").read_bytes()
    except (OSError, ValueError):
        return False


REOPEN_MAX_ATTEMPTS = 3
REOPEN_RETRY_SECONDS = 10


def reopen_if_needed(state):
    marker = USER_STATE / 'last-reopen.json'
    confirmation = read(marker)
    if confirmation.get('updated') == state.get('updated') and confirmation.get('confirmed'):
        return
    if not state.get('updated'):
        return
    if launched(state):
        write(marker, {'updated': state['updated'], 'confirmed': True})
        return

    attempts_path = USER_STATE / 'reopen-attempts.json'
    attempts = read(attempts_path)
    if attempts.get('updated') != state['updated']:
        attempts = {}
    count = attempts.get('count', 0)
    now = time.time()
    if count >= REOPEN_MAX_ATTEMPTS or 0 <= now - attempts.get('last', 0) < REOPEN_RETRY_SECONDS:
        return
    # Record the attempt before launching, including synchronous launch failures.
    write(attempts_path, {'updated': state['updated'], 'count': count + 1, 'last': now})
    Gio.Subprocess.new([LAUNCHER, '--background'], Gio.SubprocessFlags.NONE)


def official_link(entry, repository=''):
    value = entry.get('release', '')
    if repository.rstrip('/') != 'https://link2825.github.io/Encuentra-para-Ubuntu':
        return None
    if isinstance(value, str) and re.fullmatch(
            re.escape(RELEASES) + r'/tag/[A-Za-z0-9._~-]+', value):
        return value
    return None


def label(text, css=None):
    widget = Gtk.Label(label=text, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0)
    if css:
        widget.add_css_class(css)
    return widget


def notes_content(entries, repository=""):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    for entry in entries:
        box.append(label(display_version(entry['version']), 'heading'))
        found = False
        for section in entry.get('notes', []):
            title, items = section.get('title'), section.get('items')
            if not isinstance(title, str) or not isinstance(items, list) or not items:
                continue
            box.append(label(title, 'heading'))
            for item in items:
                if isinstance(item, str):
                    box.append(label(f'• {item}'))
                    found = True
        if not found:
            box.append(label('No hay novedades disponibles para esta versión.'))
        url = official_link(entry, repository)
        if url:
            box.append(Gtk.LinkButton(uri=url, label='Publicación en GitHub', halign=Gtk.Align.START))
    if not entries:
        box.append(label('No hay versiones disponibles en el historial de este canal.'))
    return box


def scrollable_notes(entries, repository):
    return Gtk.ScrolledWindow(child=notes_content(entries, repository),
                              hscrollbar_policy=Gtk.PolicyType.NEVER,
                              max_content_height=225, propagate_natural_height=True)


def publication(entry):
    for field, title in (('published', 'Publicación'), ('catalog_date', 'Catálogo firmado')):
        try:
            stamp = datetime.fromisoformat(entry.get(field, '')).astimezone()
        except (ValueError, TypeError):
            continue
        return f'{title} · {stamp:%d/%m/%Y %H:%M}'
    return ''


def message(parent, title, description):
    dialog = Adw.AlertDialog(heading=title, body=description)
    dialog.add_response('ok', 'Aceptar')
    dialog.set_default_response('ok')
    dialog.present(parent)


class UpdatesGroup(Adw.PreferencesGroup):
    def __init__(self, version, _close_app=None):
        super().__init__(title='Actualizaciones')
        self.version = version
        self.feedback = ''
        self.policy = None
        self.process = None
        self.probe_result = {}
        self.refresh_source = 0
        self.status_rows = {}
        for key, title in (
            ('installed', 'Versión instalada'), ('available', 'Versión disponible'),
            ('channel', 'Canal'), ('checked', 'Última comprobación'),
            ('updated', 'Última actualización'), ('next', 'Próxima comprobación automática'),
            ('status', 'Estado'),
        ):
            row = Adw.ActionRow(title=title, use_markup=False, title_lines=0, subtitle_lines=0)
            self.status_rows[key] = row
            self.add(row)

        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6)
        self.add(actions)
        self.spinner = Gtk.Spinner(visible=False)
        actions.append(self.spinner)
        self.check = self.button('Buscar actualizaciones', self.check_now, actions)
        self.cancel = self.button('Cancelar', self.cancel_probe, actions)
        self.cancel.set_visible(False)
        self.install = self.button('Actualizar ahora', self.show_available)
        self.news = self.button('Ver novedades', self.show_available)
        self.history = self.button('Historial de versiones', self.show_history)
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

    def button(self, title, callback, box=None):
        button = Gtk.Button(label=title, halign=Gtk.Align.START, margin_top=4)
        button.connect('clicked', callback)
        (box.append if box is not None else self.add)(button)
        return button

    def on_map(self, *_):
        self.refresh()
        self.refresh_source = GLib.timeout_add_seconds(2, self.refresh)

    def on_unmap(self, *_):
        if self.refresh_source:
            GLib.source_remove(self.refresh_source)
            self.refresh_source = 0

    def state(self):
        system = get_status()
        configuration = read(REPOSITORY_CONFIG)
        channel = configuration.get('channel', 'stable')
        repository = configuration.get('uri', '')
        if not repository:
            return {'status': 'unconfigured', 'channel': channel}

        def same_origin(state):
            return (state.get('channel') == channel and state.get('installed') == self.version
                    and state.get('repository', repository) == repository)

        history = {'updated': system.get('updated')}
        if not same_origin(system):
            system = history | {'channel': channel, 'repository': repository}
        latest = self.probe_result
        if (same_origin(latest) and latest.get('checked', 0) >= system.get('checked', 0)
                and system.get('status') not in ACTIVE):
            return history | latest
        return system

    def refresh(self):
        state = self.state()
        policy = read(STATE / 'policy.json')
        hours = policy.get('hours', 24)
        if self.policy != policy:
            self.auto_check.set_active(policy.get('automatic_check', True))
            self.auto_install.set_active(policy.get('automatic_install', True))
            self.frequency.set_selected(HOURS.index(hours))
            self.policy = policy
        configured = REPOSITORY_CONFIG.is_file()
        status = state.get('status')
        idle = self.process is None
        system = get_status()
        last_auto = (system.get('checked', 0) if system.get('channel') == state.get('channel')
                     and system.get('repository', state.get('repository')) == state.get('repository') else 0)
        if policy.get('automatic_check', True):
            next_check = date(last_auto + hours * 3600) if last_auto else 'En el próximo ciclo del temporizador'
        else:
            next_check = 'Desactivada'
        info = {
            'installed': display_version(self.version),
            'available': display_version(state.get('available') or '—'),
            'channel': 'Pruebas' if state.get('channel') == 'testing' else 'Estable',
            'checked': date(state.get('checked')),
            'updated': date(state.get('updated')),
            'next': next_check if configured else 'Repositorio sin configurar',
            'status': self.feedback or MESSAGES.get(status, 'Sin comprobaciones registradas'),
        }
        for key, value in info.items():
            self.status_rows[key].set_subtitle(value)
        self.check.set_sensitive(configured and idle and status not in ACTIVE)
        self.history.set_sensitive(configured and idle and status not in ACTIVE)
        self.save.set_sensitive(idle and status not in ACTIVE)
        self.install.set_visible(bool(state.get('available')) and status not in ACTIVE)
        self.news.set_visible(self.install.get_visible())
        self.install.set_sensitive(idle)
        self.news.set_sensitive(idle)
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
        self.feedback = 'Guardando preferencias…'
        self.process = Gio.Subprocess.new(
            ['/usr/bin/pkexec', '--disable-internal-agent', HELPER, 'policy', *flags,
             str(HOURS[self.frequency.get_selected()])], Gio.SubprocessFlags.NONE)
        self.process.wait_async(None, self.policy_finished)
        self.refresh()

    def policy_finished(self, process, result):
        process.wait_finish(result)
        self.feedback = '' if process.get_successful() else 'No se guardaron las preferencias del equipo.'
        self.process = None
        self.refresh()

    def check_now(self, *_args, history=False):
        if self.process is not None:
            return
        try:
            self.process = Gio.Subprocess.new([HELPER, 'probe'], Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error:
            message(self, 'No se pudo buscar', 'No se pudo iniciar la comprobación. Puedes reintentar.')
            return
        self.feedback = MESSAGES['checking']
        self.spinner.set_visible(True)
        self.spinner.start()
        self.cancel.set_visible(True)
        self.process.communicate_utf8_async(None, None, self.probe_finished, history)
        self.refresh()

    def cancel_probe(self, *_):
        if self.process is not None and self.spinner.get_visible():
            self.process.send_signal(signal.SIGTERM)
            self.feedback = MESSAGES['cancelled']

    def probe_finished(self, process, result, history):
        try:
            _, output, _ = process.communicate_utf8_finish(result)
            response = json.loads(output) if process.get_successful() else {}
        except (GLib.Error, ValueError):
            response = {}
        cancelled = self.feedback == MESSAGES['cancelled']
        self.feedback = MESSAGES['cancelled'] if cancelled else ''
        self.process = None
        self.spinner.stop()
        self.spinner.set_visible(False)
        self.cancel.set_visible(False)
        cfg = read(REPOSITORY_CONFIG)
        if response.get('repository') and (response['repository'] != cfg.get('uri')
                                           or response.get('channel') != cfg.get('channel', 'stable')):
            response = {'status': 'changed'}
        self.probe_result = response
        self.refresh()
        if cancelled or not self.get_mapped():
            return
        status = response.get('status')
        if history and status in ('available', 'current'):
            self.show_history()
        elif status == 'available':
            self.show_available()
        elif status == 'current':
            channel = 'Pruebas' if response['channel'] == 'testing' else 'Estable'
            message(self, 'Encuentra está actualizado',
                    f"{display_version(self.version)} · {channel}\nÚltima comprobación: {date(response['checked'])}")
        else:
            message(self, 'No se pudo buscar',
                    MESSAGES.get(status, 'La comprobación no respondió.') + ' Puedes reintentar.')

    def show_history(self, *_):
        state = self.state()
        if 'releases' not in state:
            self.check_now(history=True)
            return
        dialog = Adw.AlertDialog(heading='Historial de versiones', content_width=440,
                                 extra_child=scrollable_notes(state['releases'], state.get('repository', '')))
        dialog.add_response('ok', 'Aceptar')
        dialog.present(self)

    def show_available(self, *_):
        state = self.state()
        version = state.get('available')
        if not version:
            return
        releases = state.get('releases', [])
        selected = next((entry for entry in releases if entry['version'] == version), {'version': version})
        # The backend supplies a descending Debian-ordered list for this signed suite.
        apt_pkg.init_system()
        visible = [entry for entry in releases
                   if (apt_pkg.version_compare(entry['version'], self.version) > 0
                       and apt_pkg.version_compare(entry['version'], version) <= 0)]
        repository = state.get('repository', '')
        channel = 'Estable' if state.get('channel') == 'stable' else 'Pruebas'
        if repository.rstrip('/') != 'https://link2825.github.io/Encuentra-para-Ubuntu':
            channel += ' · Laboratorio'
        details = [f'Instalada · {display_version(self.version)}', f'Disponible · {display_version(version)}']
        metadata = [publication(selected), GLib.format_size(selected['size']) if selected.get('size') else '', channel]
        dialog = Adw.AlertDialog(
            heading='Actualización disponible', content_width=440,
            body='\n'.join(['  |  '.join(details), '  ·  '.join(item for item in metadata if item)]),
            extra_child=scrollable_notes(visible or [selected], repository),
        )
        dialog.add_response('later', 'Ahora no')
        dialog.add_response('install', 'Actualizar ahora')
        dialog.set_close_response('later')
        dialog.set_response_appearance('install', Adw.ResponseAppearance.SUGGESTED)
        dialog.connect('response::install', lambda *_: self.start_install(version))
        dialog.present(self)

    def start_install(self, version):
        try:
            Gio.Subprocess.new([sys.executable, str(Path(__file__)), '--install', version],
                               Gio.SubprocessFlags.NONE)
        except GLib.Error:
            message(self, 'No se pudo iniciar la instalación', 'Vuelve a intentarlo desde Actualizaciones.')


class InstallProgress(Adw.Application):
    def __init__(self, version):
        super().__init__(application_id='local.encuentra.UpdateProgress',
                         flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.version = version
        self.operation = uuid.uuid4().hex
        self.process = None
        self.restarting = False
        self.deadline = 0
        self.pulse = 0

    def do_activate(self):
        if self.get_active_window():
            self.get_active_window().present()
            return
        self.window = Adw.ApplicationWindow(application=self, title='Actualizar Encuentra', default_width=380, resizable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=14,
                      margin_bottom=14, margin_start=16, margin_end=16)
        self.window.set_content(box)
        box.append(label(f'Encuentra {display_version(self.version)}', 'title-2'))
        self.stage = label('Esperando autorización…')
        box.append(self.stage)
        self.bar = Gtk.ProgressBar(visible=False)
        box.append(self.bar)
        actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.details = Gtk.Button(label='Ver novedades', visible=False)
        self.details.connect('clicked', lambda *_: Gio.Subprocess.new([LAUNCHER, '--news'],
                                                                     Gio.SubprocessFlags.NONE))
        actions.append(self.details)
        self.action = Gtk.Button(label='Cancelar')
        self.action.connect('clicked', self.cancel)
        actions.append(self.action)
        box.append(actions)
        self.window.connect('close-request', lambda *_: self.process is not None or self.restarting)
        self.window.present()
        try:
            self.process = Gio.Subprocess.new(
                ['/usr/bin/pkexec', '--disable-internal-agent', HELPER, 'install', self.version,
                 '--operation', self.operation], Gio.SubprocessFlags.STDIN_PIPE)
        except GLib.Error:
            self.finish('No se pudo iniciar el instalador.')
            return
        self.process.wait_async(None, self.installed)
        self.pulse = GLib.timeout_add(250, self.refresh)

    def cancel(self, *_):
        if self.process is not None:
            try:
                self.process.get_stdin_pipe().write_all(b'cancel\n', None)
                self.action.set_sensitive(False)
            except GLib.Error:
                pass
        else:
            self.window.close()

    def refresh(self):
        if self.restarting:
            if launched(get_status()):
                state = get_status()
                self.details.set_visible(True)
                self.finish(f"Actualización completada · Encuentra volvió a abrirse\n"
                            f"{display_version(state.get('previous', '—'))} → "
                            f"{display_version(self.version)} · {date(state.get('updated'))}")
                return GLib.SOURCE_REMOVE
            if time.monotonic() >= self.deadline:
                self.finish('El paquete quedó instalado, pero no se pudo confirmar el reinicio de Encuentra.')
                return GLib.SOURCE_REMOVE
        elif self.process is not None:
            state = get_status()
            if state.get('operation') == self.operation:
                status = state.get('status')
                self.stage.set_text(MESSAGES.get(status, 'Preparando la instalación…'))
                if status in ('installing', 'verifying_install', 'recovering'):
                    self.action.set_sensitive(False)
                self.bar.set_visible(status == 'downloading')
                if status == 'downloading' and state.get('total'):
                    amount, total = state.get('downloaded', 0), state['total']
                    fraction = min(1., max(0., amount / total))
                    self.bar.set_fraction(fraction)
                    self.bar.set_text(f'{GLib.format_size(amount)} de {GLib.format_size(total)} · {fraction:.0%}')
                    self.bar.set_show_text(True)
                    return GLib.SOURCE_CONTINUE
        self.bar.set_show_text(False)
        if self.bar.get_visible():
            self.bar.pulse()
        return GLib.SOURCE_CONTINUE

    def installed(self, process, result):
        process.wait_finish(result)
        code = process.get_exit_status() if process.get_if_exited() else -1
        self.process = None
        state = get_status()
        if code == 0 and state.get('operation') == self.operation and state.get('installed') == self.version:
            self.restarting = True
            self.deadline = time.monotonic() + 25
            self.stage.set_text(MESSAGES['restarting'])
            self.bar.set_visible(False)
            self.action.set_sensitive(False)
            try:
                Gio.Subprocess.new([LAUNCHER, '--background', '--updates'], Gio.SubprocessFlags.NONE)
            except GLib.Error:
                pass
            return
        failure = {75: 'Ya hay otra operación de actualización.', 126: 'Autorización cancelada.',
                   127: 'No se concedió la autorización.'}.get(code)
        if not failure and state.get('operation') == self.operation:
            failure = MESSAGES.get(state.get('status'))
            if state.get('status') == 'installation_error':
                failure += ' Consulta el estado de dpkg antes de reintentar.'
        if self.pulse:
            GLib.source_remove(self.pulse)
        self.finish(failure or 'No se pudo completar la actualización.')

    def finish(self, result):
        self.restarting = False
        self.stage.set_text(result)
        self.bar.set_visible(False)
        self.action.set_label('Aceptar')
        self.action.set_sensitive(True)


def resume_background(reopen=False):
    deadline = time.monotonic() + 620
    while get_status().get('pending') and transaction_running() and time.monotonic() < deadline:
        time.sleep(0.5)
    with APP_LOCK.open() as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
    args = [LAUNCHER, '--background']
    if reopen:
        args.append('--updates')
    os.execv(LAUNCHER, args)


if __name__ == '__main__':
    if os.geteuid() == 0:
        raise SystemExit(1)
    set_process_name()
    if len(sys.argv) == 3 and sys.argv[1] == '--install':
        raise SystemExit(InstallProgress(sys.argv[2]).run([sys.argv[0]]))
    if '--resume-background' in sys.argv[1:]:
        resume_background('--updates' in sys.argv[1:])
    loop = GLib.MainLoop()

    def poll():
        if not Path(__file__).is_file():
            loop.quit()
            return False
        return notify()

    notify()
    GLib.timeout_add_seconds(10, poll)
    loop.run()
