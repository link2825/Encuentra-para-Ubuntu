"""Run under Xvfb with a private D-Bus and GSettings memory backend."""
import json
from types import SimpleNamespace
from unittest.mock import patch

import gui_gtk4
from gi.repository import Adw, Gio, Gtk
import engine
from update_client import UpdatesGroup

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
app.preferences()
assert app.preferences_dialog.get_visible()
group = next(widget for widget in app._walk(app.preferences_dialog)
             if isinstance(widget, UpdatesGroup))
assert group.status_rows['installed'].get_subtitle() == gui_gtk4.VERSION
assert group.status_rows['channel'].get_subtitle() == 'Estable'
assert group.auto_check.get_active()
assert group.auto_install.get_active()
assert group.notifications.get_active()
assert group.frequency.get_model().get_string(group.frequency.get_selected()) == '24 horas'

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
app.window.set_default_size(1150, 640)
assert app.window.get_default_size() == (1150, 640)
assert engine.is_remote('smb://example.invalid/archivos')
assert isinstance(app.file_ref('smb://example.invalid/archivos'), Gio.File)
app.quit()
app.pool.shutdown()
print('GTK4: configuración, arranque en segundo plano, atajo, búsqueda local, selección, menú, panel y tamaño.')
