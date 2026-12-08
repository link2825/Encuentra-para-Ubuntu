"""Run under Xvfb with a private D-Bus and GSettings memory backend."""
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import gui_gtk4
from gi.repository import Adw, Gio, GLib, Gtk
import engine
import update_client
from update_client import UpdatesGroup

update_client.STATE = engine.DATA / 'update-fixture'
update_client.REPOSITORY_CONFIG = Path('/nonexistent-encuentra-test-config')

engine.DATA.mkdir(parents=True, exist_ok=True)
folder = engine.DATA.parent / 'documentos'
folder.mkdir()
file = folder / 'Informe local.txt'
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

app.activate()
help_dialog = app.search_help()
assert help_dialog.get_visible() and help_dialog.get_title() == 'Búsqueda inteligente'
assert any(isinstance(item, Gtk.Label) and 'documentos word enero' in item.get_label()
           for item in app._walk(help_dialog))
help_dialog.close()
app.preferences(show_updates=True)
assert app.preferences_dialog.get_visible()
assert app.preferences_dialog.get_title() == f'Configuración de Encuentra — {gui_gtk4.DISPLAY_VERSION}'
if '~test' in gui_gtk4.VERSION:
    assert gui_gtk4.DISPLAY_VERSION == gui_gtk4.VERSION.replace('~test', ' TEST')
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

candidate = '0.8.14~test1'
items = [f'Novedad {number} ' + ('texto-largo-' * 30) for number in range(30)]
release = {'version': candidate, 'notes': [{'title': 'Mejoras', 'items': items}]}
with patch.object(group, 'state', return_value={'available': candidate, 'releases': [release]}):
    group.show_available()
dialog = app.preferences_dialog.get_visible_dialog()
content = dialog.get_extra_child()
notes = content.get_first_child().get_next_sibling()
assert dialog.get_content_width() == 640
assert '0.8.14 TEST1' in dialog.get_body()
assert '~test' not in dialog.get_body()
assert notes.get_first_child().get_label() == '0.8.14 TEST1'
assert any(isinstance(widget, Gtk.Label) and items[-1] in widget.get_label()
           for widget in app._walk(notes))
assert content.get_last_child().get_label().startswith('¿Deseas descargar')
scroller = notes.get_ancestor(Gtk.ScrolledWindow)
assert scroller is not None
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
assert any(isinstance(widget, Gtk.MenuButton) for widget in app._walk(rows[0]))
app.select_file(str(file), file.name, False)
assert app.details.get_visible() and app.selected_file is not None
assert rows[0].has_css_class('selected')
app.select_file(str(file), file.name, False)
assert not app.details.get_visible() and app.selected_file is None
assert not rows[0].has_css_class('selected')
version_label = next(widget for widget in app._walk(app.preferences_dialog)
                     if isinstance(widget, Gtk.Label) and widget.get_label() == f'Versión {gui_gtk4.DISPLAY_VERSION}')
for page in ('general', 'updates'):
    app.preferences_dialog.set_visible_page_name(page)
    assert version_label.get_mapped()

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
