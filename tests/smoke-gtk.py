"""Run under Xvfb with a private D-Bus and GSettings memory backend."""
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import gui_gtk4
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk
import engine
import update_client
from update_client import UpdatesGroup

update_client.STATE = engine.DATA / 'update-fixture'
update_client.REPOSITORY_CONFIG = Path('/nonexistent-encuentra-test-config')

engine.DATA.mkdir(parents=True, exist_ok=True)
folder = engine.DATA.parent / 'documentos'
folder.mkdir()
file = folder / 'Informe 100%20 local.txt'
file.write_text('fixture')
engine.CONFIG.write_text(json.dumps({'roots': [{'path': str(folder)}]}))
assert engine.scan()
with engine.database() as conn:
    matches = engine.search(conn, engine.settings(), engine.local_filters('informe'))
    assert len(matches) == 1 and matches[0][:2] == (str(file), file.name)

app = gui_gtk4.Encuentra()
assert app.register()
with patch.object(app, 'hold') as hold:
    assert app.do_command_line(SimpleNamespace(get_arguments=lambda: ['encuentra', '--background'])) == 0
    hold.assert_called_once()
    assert app.window is None

with patch.object(app, 'build', side_effect=RuntimeError('fallo gráfico simulado')) as build:
    for _ in range(6):
        app.activate()
    assert build.call_count == 3
    assert app.window is None
    failure = update_client.read(app.activation_record)
    assert failure['attempts'] == 3
    update_client.write(app.activation_record, failure | {'at': time.time() - 31})
app.activate()
assert app.window is not None
app.activation_succeeded()
window = app.window
with patch.object(app, 'focus_search') as focus:
    for _ in range(6):
        app.activate()
    assert app.window is window and not focus.called
assert app.key_pressed(None, Gdk.KEY_Escape, 0, 0)
assert not window.get_visible()
app.activate()
assert window.get_visible() and app.window is window
def background_rgb(surface):
    snapshot = Gtk.Snapshot()
    snapshot.render_background(window.get_style_context(), 0, 0, 80, 80)
    if surface is not window:
        snapshot.render_background(surface.get_style_context(), 0, 0, 80, 80)
    texture = window.get_renderer().render_texture(snapshot.to_node(), None)
    stream = Gio.MemoryInputStream.new_from_bytes(texture.save_to_png_bytes())
    pixels = GdkPixbuf.Pixbuf.new_from_stream(stream, None)
    center = 40 * pixels.get_rowstride() + 40 * pixels.get_n_channels()
    return tuple(pixels.get_pixels()[center:center + 3])


def contrast(widget, surface):
    background = tuple(v / 255 for v in background_rgb(surface))
    foreground = widget.get_color()

    def luminance(rgb):
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * weight for v, weight in zip(linear, (.2126, .7152, .0722)))

    opacity = widget.get_opacity() * foreground.alpha
    visible = tuple(ink * opacity + base * (1 - opacity) for ink, base in
                    zip((foreground.red, foreground.green, foreground.blue), background))
    levels = sorted((luminance(visible), luminance(background)))
    return (levels[1] + .05) / (levels[0] + .05)


panel = app.section('Contraste')
detail_link = Gtk.Label(label='Ruta de prueba')
detail_link.add_css_class('file-path')
app.details.append(detail_link)
style = app.get_style_manager()
assert style.get_dark()
for scheme in (Adw.ColorScheme.FORCE_LIGHT, Adw.ColorScheme.FORCE_DARK):
    style.set_color_scheme(scheme)
    assert background_rgb(window) == (33, 29, 41)
    assert background_rgb(panel) == (53, 48, 63)
    for label, widget, background in (('estado', app.status, window),
                                      ('índice', app.index_status, window),
                                      ('buscador', app.entry, app.entry),
                                      ('sección', panel.get_first_child(), panel),
                                      ('enlace en detalle', detail_link, app.details)):
        value = contrast(widget, background)
        print(f'Contraste {scheme.value_nick} {label}: {value:.2f}:1', flush=True)
        assert value >= 4.5, (scheme.value_nick, label, value)
style.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
app.sections.remove(panel)
app.details.remove(detail_link)

help_dialog = app.search_help()
assert help_dialog.get_visible() and help_dialog.get_title() == 'Búsqueda inteligente'
assert any(isinstance(item, Gtk.Label) and 'documentos word enero' in item.get_label()
           for item in app._walk(help_dialog))
help_dialog.close()
app.preferences(show_updates=True)
assert app.preferences_dialog.get_visible()
assert app.preferences_dialog.get_title() == f'Configuración de Encuentra — {gui_gtk4.DISPLAY_VERSION}'
if '~test' in gui_gtk4.VERSION:
    assert gui_gtk4.DISPLAY_VERSION == gui_gtk4.VERSION.partition('-')[0].replace('~test', ' TEST')
    banner = next(widget for widget in app._walk(app.preferences_dialog) if isinstance(widget, Adw.Banner))
    assert banner.get_revealed()
    assert gui_gtk4.DISPLAY_VERSION in banner.get_title()
assert app.focus_search() == GLib.SOURCE_REMOVE
smart = folder / 'plantilla.docm'
smart.touch()
with engine.database() as conn:
    conn.execute('INSERT INTO files VALUES(?,?,?,?,?,?)',
                 (str(folder), str(smart), smart.name, smart.name, 'docm',
                  gui_gtk4.dt.datetime(gui_gtk4.dt.date.today().year, 1, 10).timestamp()))
rows, summary, more = app.lookup('documentos word enero', True)
assert rows[0][0] == str(smart)
assert 'Word · Enero' in summary and 'Todas las ubicaciones' in summary and not more

group = next(widget for widget in app._walk(app.preferences_dialog)
             if isinstance(widget, UpdatesGroup))
assert group.status_rows['installed'].get_subtitle() == gui_gtk4.DISPLAY_VERSION
assert group.status_rows['channel'].get_subtitle() == 'Estable'
assert group.auto_check.get_active()
assert group.auto_install.get_active()
assert group.notifications.get_active()
assert group.frequency.get_model().get_string(group.frequency.get_selected()) == '24 horas'

candidate = '0.8.14~test9'
items = [f'Novedad {number} ' + ('texto-largo-' * 30) for number in range(30)]
release = {'version': candidate, 'published': '2026-12-09T09:00:00-05:00',
           'release': update_client.RELEASES + '/tag/test9', 'notes': [{'title': 'Mejoras', 'items': items}]}
with patch.object(group, 'state', return_value={'available': candidate, 'releases': [release],
                                                   'channel': 'testing', 'repository': 'https://127.0.0.1'}):
    group.show_available()
dialog = app.preferences_dialog.get_visible_dialog()
scroller = dialog.get_extra_child()
notes = scroller.get_child()
if isinstance(notes, Gtk.Viewport):
    notes = notes.get_child()
assert dialog.get_content_width() == 440
assert '0.8.14 TEST9' in dialog.get_body()
assert '09/12/2026' in dialog.get_body() and 'Laboratorio' in dialog.get_body()
assert '~test' not in dialog.get_body()
assert notes.get_first_child().get_label() == '0.8.14 TEST9'
assert any(isinstance(widget, Gtk.Label) and items[-1] in widget.get_label()
           for widget in app._walk(notes))
assert not any(isinstance(widget, Gtk.LinkButton) for widget in app._walk(notes))
adjustment = scroller.get_vadjustment()
context = GLib.MainContext.default()
deadline = time.monotonic() + 2
while adjustment.get_page_size() <= 1 and time.monotonic() < deadline:
    while context.pending():
        context.iteration(False)
    time.sleep(0.01)
assert adjustment.get_upper() > adjustment.get_page_size() > 1
adjustment.set_value(adjustment.get_upper())
assert adjustment.get_value() == adjustment.get_upper() - adjustment.get_page_size()

dialog.close()


settings = app.shortcut_settings()
legacy_path = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/legacy-fixture/'
other_path = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/unrelated-fixture/'
schema = 'org.gnome.settings-daemon.plugins.media-keys.custom-keybinding'
legacy = Gio.Settings.new_with_path(schema, legacy_path)
other = Gio.Settings.new_with_path(schema, other_path)
legacy.set_string('command', '/usr/bin/busca-ai --quick')
legacy.set_string('binding', '<Control>space')
other.set_string('command', '/usr/bin/true')
settings.set_strv('custom-keybindings', [legacy_path, other_path])
app.migrate_legacy_shortcut()
assert app.current_shortcut() == '<Control>space'
assert settings.get_strv('custom-keybindings') == [app.SHORTCUT_PATH, other_path]
assert other.get_string('command') == '/usr/bin/true'
status = Adw.ActionRow()
app.save_shortcut('<Control><Alt><Shift>F10', status)
assert app.current_shortcut() == Gtk.accelerator_name(*app.shortcut_pair('<Control><Alt><Shift>F10')), status.get_subtitle()

app.entry.set_text('informe')
app.files = matches
app.render()
rows = [widget for widget in app._walk(app.sections) if getattr(widget, 'encuentra_path', None)]
assert len(rows) == 1
menu = next(widget for widget in app._walk(rows[0]) if isinstance(widget, Gtk.MenuButton))
clipboard = window.get_clipboard()


def copy_from_menu(label):
    actions = menu.get_popover().get_child()
    button = next(button for button in app._walk(actions)
                  if isinstance(button, Gtk.Button)
                  and button.get_child().get_last_child().get_label() == label)
    button.emit('clicked')


def read_clipboard_text():
    values = []
    clipboard.read_text_async(None, lambda source, result: values.append(source.read_text_finish(result)))
    deadline = time.monotonic() + 2
    while not values and time.monotonic() < deadline:
        context.iteration(False)
        time.sleep(.005)
    assert values, 'El portapapeles no devolvió texto'
    return values[0]


copy_from_menu('Copiar ruta de la carpeta')
assert read_clipboard_text() == str(folder)
copy_from_menu('Copiar')
formats = clipboard.get_formats()
assert formats.contain_mime_type('text/uri-list')
assert formats.contain_mime_type('x-special/gnome-copied-files')
app.select_file(str(file), file.name, False)
assert app.details.get_visible() and app.selected_file is not None
assert rows[0].has_css_class('selected')
with patch.object(app, 'get_dbus_connection') as get_connection:
    copy_from_menu('Propiedades del archivo…')
    args = get_connection.return_value.call.call_args.args
    assert args[:4] == ('org.freedesktop.FileManager1', '/org/freedesktop/FileManager1',
                        'org.freedesktop.FileManager1', 'ShowItemProperties')
    assert args[4].unpack()[0] == [file.as_uri()]
    with patch.object(gui_gtk4.GioUnix.DesktopAppInfo, 'new', side_effect=TypeError):
        copy_from_menu('Propiedades del archivo…')
        assert get_connection.return_value.call.call_args.args[4].unpack() == ([file.as_uri()], '')
assert app.details.get_visible() and app.selected_file == str(file)
copy_path = next(widget for widget in app._walk(app.details)
                 if isinstance(widget, Gtk.Button) and widget.get_tooltip_text() == 'Copiar ruta de la carpeta')
copy_path.emit('clicked')
assert read_clipboard_text() == str(folder)
app.clipboard_folder_path(str(folder), True)
assert read_clipboard_text() == str(folder)
remote_folder = 'smb://equipo-de-prueba/documentos/Actas%20%23'
app.clipboard_folder_path(f'{remote_folder}/informe.pdf', False)
assert read_clipboard_text() == remote_folder
app.select_file(str(file), file.name, False)
assert not app.details.get_visible() and app.selected_file is None
assert not rows[0].has_css_class('selected')
version_label = next(widget for widget in app._walk(app.preferences_dialog)
                     if isinstance(widget, Gtk.Label) and widget.get_label() == f'Versión {gui_gtk4.DISPLAY_VERSION}')
for page in ('general', 'updates'):
    app.preferences_dialog.set_visible_page_name(page)
    assert version_label.get_mapped()

app.preferences_dialog.set_visible_page_name('general')
header = version_label.get_ancestor(Adw.HeaderBar)
gtk_settings = Gtk.Settings.get_default()
font = gtk_settings.get_property('gtk-font-name')
gtk_settings.set_property('gtk-font-name', 'Sans 13')
context = GLib.MainContext.default()
deadline = time.monotonic() + 2
while time.monotonic() < deadline:
    while context.pending():
        context.iteration(False)
    tabs = [widget for widget in app._walk(header)
            if isinstance(widget, Gtk.Label) and widget.get_label() == 'Actualizaciones'
            and widget.get_mapped() and widget.get_width() > 0]
    if any(not tab.get_layout().is_ellipsized() for tab in tabs):
        break
    time.sleep(.01)
else:
    raise AssertionError(f'La pestaña Actualizaciones se trunca con la ventana de {app.preferences_dialog.get_width()} px')
assert version_label.get_mapped()
gtk_settings.set_property('gtk-font-name', font)

with patch.object(gui_gtk4.subprocess, 'Popen') as launch, patch.object(GLib, 'timeout_add'):
    process = launch.return_value
    process.poll.return_value = None
    app.index_run.emit('clicked')
    assert '--index-local' in launch.call_args.args[0] and '--force' in launch.call_args.args[0]
    assert app.index_progress.get_visible()
    assert app.index_progress.get_text() == 'Preparando recorrido…'
    assert not app.index_run.get_sensitive()
    gui_gtk4.write_progress(1, 2, '', '', 200, ticket=app.scan_ticket)
    assert app.poll_manual_scan() == GLib.SOURCE_CONTINUE
    assert app.index_progress.get_fraction() == .5
    assert '200' in app.index_progress.get_text()
    gui_gtk4.write_progress(2, 2, '', '', 0, ticket=app.scan_ticket, finished=True)
    process.poll.return_value = 0
    with patch.object(app, 'poll_index'):
        assert app.poll_manual_scan() == GLib.SOURCE_REMOVE
    assert app.index_progress.get_fraction() == 1
    assert app.index_progress.get_text() == 'Recorrido terminado · 2 ubicaciones'

with patch.object(gui_gtk4.subprocess, 'Popen') as launch, patch.object(GLib, 'timeout_add'):
    app.index_all.emit('clicked')
    args = launch.call_args.args[0]
    assert '--index' in args and '--prune-retired' in args
    gui_gtk4.write_progress(2, 2, '', '', 0, ticket=app.scan_ticket, finished=True)
    launch.return_value.poll.return_value = 0
    with patch.object(app, 'poll_index'):
        assert app.poll_manual_scan() == GLib.SOURCE_REMOVE

config_before_smb = engine.settings()
smb_roots = [f'smb://example.invalid/recurso/carpeta-{index}' for index in range(4)]
smb_group = Adw.PreferencesGroup()
with patch.object(app, 'refresh') as refresh:
    for uri in smb_roots:
        chooser = SimpleNamespace(select_folder_finish=lambda _, uri=uri: Gio.File.new_for_uri(uri))
        app.folder_selected(chooser, None, smb_group)
    refresh.assert_not_called()
assert all(item['smb_index_after'] is None for item in engine.settings()['roots'] if item['path'] in smb_roots)
with patch.object(GLib, 'idle_add') as idle:
    app.on_preferences_closed(app.preferences_dialog)
    idle.assert_any_call(app.show_smb_schedule, 4, 60)
deadlines = {item['smb_index_after'] for item in engine.settings()['roots'] if item['path'] in smb_roots}
assert len(deadlines) == 1 and 3595 <= deadlines.pop() - time.time() <= 3600
with patch.object(gui_gtk4.subprocess, 'Popen') as launch, patch.object(GLib, 'timeout_add'):
    app.index_now()
    launch.assert_called_once()
    assert '--prune-retired' not in launch.call_args.args[0]
    assert {argument.split('=', 1)[1] for argument in launch.call_args.args[0]
            if argument.startswith('--index-smb-root=')} == set(smb_roots)
    gui_gtk4.write_progress(4, 4, '', '', 0, ticket=app.scan_ticket, finished=True)
    launch.return_value.poll.return_value = 0
    with patch.object(app, 'poll_index'):
        assert app.poll_manual_scan() == GLib.SOURCE_REMOVE
    assert not any(item.get('smb_index_pending') for item in engine.settings()['roots'])
app.smb_index.close()
engine.save(config_before_smb)

app.window.set_default_size(1150, 640)
assert app.window.get_default_size() == (1150, 640)
assert engine.is_remote('smb://example.invalid/archivos')
assert isinstance(app.file_ref('smb://example.invalid/archivos'), Gio.File)
update = {'status': 'closing', 'pending': '0.8.13~test2', 'verified': True}
with patch.object(gui_gtk4, 'get_status', return_value=update), \
        patch.object(gui_gtk4, 'transaction_running', return_value=True):
    with patch.object(app, 'pending', 1):
        assert app.check_background_update() == GLib.SOURCE_CONTINUE
    with patch.object(app, 'background_jobs', {object()}):
        assert app.check_background_update() == GLib.SOURCE_CONTINUE
    # The test populated the worker pool through the file details panel.
    app.pool.shutdown()
    context = GLib.MainContext.default()
    while app.background_jobs:
        assert context.iteration(False)
    with patch.object(app, 'quit') as quit_app:
        assert app.check_background_update() == GLib.SOURCE_REMOVE
        assert app.resume_after_update
        quit_app.assert_called_once()
app.quit()
print('GTK4: configuración, arranque en segundo plano, atajo, búsqueda local, selección, menú, panel y tamaño.')
