from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / 'packaging/usr/lib/encuentra/update_client.py'
spec = spec_from_file_location('update_client', path)
client = module_from_spec(spec)
spec.loader.exec_module(client)


class Notifications(unittest.TestCase):
    def test_release_candidate_display(self):
        self.assertEqual(client.display_version('0.8.14~test5+rc1'), '0.8.14 RC1')
        self.assertEqual(client.display_version('0.8.14~test4-6'), '0.8.14 TEST4')

    def test_notifications_follow_user_preferences_and_persist_deduplication(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(client, 'USER_STATE', Path(directory)), \
                patch.object(client, 'STATE', Path(directory)), \
                patch.object(client, 'get_status') as status, \
                patch.object(client, 'launched', return_value=True), \
                patch.object(client.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as send:
            status.return_value = {'status': 'available', 'available': '0.8.12-1'}
            client.notify()
            status.return_value['status'] = 'deferred'
            client.notify()
            self.assertEqual(send.call_count, 1)
            client.write(client.USER_STATE / 'preferences.json', {'notifications': False})
            status.return_value = {'status': 'complete', 'installed': '0.8.12-1'}
            client.notify()
            self.assertEqual(send.call_count, 1)
            client.write(client.USER_STATE / 'preferences.json', {'notifications': True})
            client.notify()
            client.notify()
            self.assertEqual(send.call_count, 2)

    def test_reopen_retries_failed_process_and_confirms_running_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            launcher = folder / 'gui_gtk4.py'
            launcher.write_text("""#!/usr/bin/python3
import json, os, time
from pathlib import Path
state = Path(__file__).parent
failed = state / 'failed'
if not failed.exists():
    failed.touch()
    raise SystemExit(1)
(state / 'running.json').write_text(json.dumps({
    'pid': os.getpid(), 'version':'0.8.14~test4', 'started': int(time.time())
}))
while not (state / 'stop').exists():
    time.sleep(.02)
(state / 'stopped').touch()
""")
            launcher.chmod(0o700)
            state = {'updated': int(time.time()) - 1, 'installed': '0.8.14~test4'}
            clock = time.monotonic
            with patch.object(client, 'USER_STATE', folder), patch.object(client, 'LAUNCHER', str(launcher)), \
                    patch.object(client, 'REOPEN_RETRY_SECONDS', 0):
                try:
                    client.reopen_if_needed(state)
                    deadline = clock() + 3
                    while not (folder / 'failed').exists() and clock() < deadline:
                        time.sleep(.02)
                    self.assertTrue((folder / 'failed').exists())
                    self.assertFalse((folder / 'last-reopen.json').exists())
                    client.reopen_if_needed(state)
                    deadline = clock() + 3
                    while not client.launched(state) and clock() < deadline:
                        time.sleep(.02)
                    self.assertTrue(client.launched(state))
                    client.reopen_if_needed(state)
                    self.assertTrue(client.read(folder / 'last-reopen.json')['confirmed'])
                    self.assertEqual(client.read(folder / 'reopen-attempts.json')['count'], 2)
                finally:
                    (folder / 'stop').touch()
                    deadline = clock() + 1
                    while client.launched(state) and not (folder / 'stopped').exists() and clock() < deadline:
                        time.sleep(.02)

    def test_reopen_cooldown_and_limit(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(client, 'USER_STATE', Path(directory)), \
                patch.object(client, 'launched', return_value=False), \
                patch.object(client.Gio, 'Subprocess', SimpleNamespace(new=unittest.mock.Mock())):
            state = {'updated': 90, 'installed': '0.8.14~test4'}
            with patch.object(client.time, 'time', side_effect=[100, 101, 110, 120, 130]):
                for _ in range(5):
                    client.reopen_if_needed(state)
            self.assertEqual(client.Gio.Subprocess.new.call_count, 3)
            self.assertFalse((client.USER_STATE / 'last-reopen.json').exists())
