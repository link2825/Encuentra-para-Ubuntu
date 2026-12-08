"""Verify that rendering an indexed icon never opens a GVfs file reference."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packaging/usr/lib/encuentra'))
import gui_gtk4


class FileIconTests(unittest.TestCase):
    def test_uses_indexed_basename_for_documents_and_folders(self):
        with (patch.object(gui_gtk4.Encuentra, 'file_ref', side_effect=AssertionError('Gio.File innecesario')),
              patch.object(gui_gtk4, 'Gtk') as gtk):
            for name, directory, expected_icon in (
                    ('Mi informe.pdf', False, 'application-pdf'),
                    ('Informes', True, 'inode-directory')):
                with self.subTest(name=name):
                    gui_gtk4.Encuentra.file_icon(name, directory, 42)
                    icon = gtk.Image.new_from_gicon.call_args.args[0]
                    self.assertIn(expected_icon, icon.get_names())
                    gtk.Image.new_from_gicon.return_value.set_pixel_size.assert_called_with(42)


if __name__ == '__main__':
    unittest.main()
