"""The GUI must serialize GVfs metadata without holding up local jobs."""
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packaging/usr/lib/encuentra'))
import gui_gtk4


class RemoteMetadataTests(unittest.TestCase):
    def test_remote_jobs_wait_while_local_jobs_can_finish(self):
        app = gui_gtk4.Encuentra()
        release = Event()
        started = Event()
        second_started = Event()

        def read(path, directory):
            if path.endswith('/first'):
                started.set()
                if not release.wait(4):
                    raise TimeoutError('La prueba no liberó el primer trabajo')
            elif path.endswith('/second'):
                second_started.set()
            return path

        try:
            with patch.object(app, 'read_metadata', side_effect=read):
                first = app.submit_metadata('smb://fixture/share/first', False)
                self.assertTrue(started.wait(2))
                second = app.submit_metadata('google-drive://fixture/second', False)
                local = app.submit_metadata('/tmp/fixture', False)
                self.assertEqual(local.result(timeout=2), '/tmp/fixture')
                self.assertFalse(second_started.is_set())
                self.assertTrue({first, second}.issubset(app.background_jobs))
                status = {'status': 'closing', 'pending': '0.8.14~test2', 'verified': True}
                with (patch.object(gui_gtk4, 'get_status', return_value=status),
                      patch.object(gui_gtk4, 'transaction_running', return_value=True),
                      patch.object(app, 'quit') as quit_application):
                    self.assertEqual(app.check_background_update(), gui_gtk4.GLib.SOURCE_CONTINUE)
                    quit_application.assert_not_called()
                release.set()
                self.assertEqual(first.result(timeout=2), 'smb://fixture/share/first')
                self.assertEqual(second.result(timeout=2), 'google-drive://fixture/second')
        finally:
            release.set()
            app.pool.shutdown(wait=True)
            app.remote_metadata_pool.shutdown(wait=True)


if __name__ == '__main__':
    unittest.main()
