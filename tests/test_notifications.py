from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / 'packaging/usr/lib/encuentra/update_client.py'
spec = spec_from_file_location('update_client', path)
client = module_from_spec(spec)
spec.loader.exec_module(client)


class Notifications(unittest.TestCase):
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
