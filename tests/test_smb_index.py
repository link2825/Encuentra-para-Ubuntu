from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from gi.repository import Gio, GLib

import engine
import smb_index


class SMBIndexTests(unittest.TestCase):
    def test_notification_is_scoped_to_a_safe_parent(self):
        self.assertEqual(smb_index.notification_parent('0001 nombre.pdf'), ())
        self.assertEqual(smb_index.notification_parent(r'0005 área\otro nombre.pdf'), ('área',))
        self.assertIsNone(smb_index.notification_parent(r'0005 ..\otra carpeta\archivo'))
        self.assertIsNone(smb_index.notification_parent('0001 /fuera'))
        self.assertIsNone(smb_index.notification_parent('NOTIFY_ENUM_DIR'))
        for uri in ('smb://servidor/recurso/..', 'smb://servidor/recurso/a%2Fb',
                    'smb://cuenta:valor@servidor/recurso'):
            with self.assertRaises(ValueError):
                smb_index.share_location(uri)

    def test_opt_in_required_and_failed_inventory_preserves_rows(self):
        root = 'smb://servidor/recurso'
        legacy = root + '/documento.pdf'
        with TemporaryDirectory() as temporary, patch.multiple(
                engine, DATA=Path(temporary), CONFIG=Path(temporary) / 'config.json'):
            engine.save({'roots': [{'path': root}]})
            monitor = smb_index.SMBIndex()
            monitor.load_options(20)
            self.assertEqual(monitor.options, {})
            engine.save({'roots': [{'path': root}], 'smb_index': {'roots': {root: 'guest'}}})
            monitor.load_options(30)
            self.assertEqual(monitor.options, {root: 'guest'})
            self.assertEqual(monitor.next_repass[root], 60)
            with engine.database() as conn:
                conn.execute(engine.UPSERT_FILE, (root, legacy, 'documento.pdf', 'documento.pdf', 'pdf', 1))
            monitor.repasses[(root, ())] = True
            error = GLib.Error.new_literal(Gio.io_error_quark(), 'sin conexión', Gio.IOErrorEnum.TIMED_OUT)
            with patch.object(smb_index, 'inventory', side_effect=error):
                monitor.list_one(60)
            self.assertTrue(monitor.repasses[(root, ())])
            with engine.search_database() as conn:
                self.assertEqual(conn.execute('SELECT path FROM files').fetchall(), [(legacy,)])

    def test_overflow_queues_scope_repass_and_normal_event_only_queues_parent(self):
        root = 'smb://servidor/recurso/carpeta'
        monitor = smb_index.SMBIndex()
        monitor.watches[root] = (SimpleNamespace(stdout=SimpleNamespace(fileno=lambda: 11)), b'')
        with patch.object(smb_index.os, 'read', return_value=b'0001 rama\\archivo.txt\nNOTIFY_ENUM_DIR\n'):
            monitor.receive(root)
        self.assertEqual(monitor.hints, {(root, ('rama',)): False})
        self.assertEqual(monitor.repasses, {(root, ()): True})

    def test_repass_without_starting_a_notification_client(self):
        root = 'smb://servidor/recurso'
        config = {'roots': [{'path': root}], 'smb_index': {'roots': {root: 'repass'}}}
        monitor = smb_index.SMBIndex()
        with patch.object(engine, 'settings', return_value=config):
            monitor.load_options(100)
        self.assertEqual(monitor.next_repass, {root: 130})
        with patch.object(monitor, 'command') as command:
            monitor.start_watches(130)
        command.assert_not_called()

    def test_new_roots_do_not_start_while_editing_or_before_batch_deadline(self):
        roots = [f'smb://servidor/recurso/{index}' for index in range(4)]
        config = {'roots': [], 'smb_index': {'roots': {}, 'minutes': 60}}
        monitor = smb_index.SMBIndex()
        with patch.object(engine, 'settings', return_value=config), \
                patch.object(smb_index.time, 'time', return_value=1000) as clock:
            for root in roots:
                config['roots'].append({'path': root, 'smb_index_after': None})
                config['smb_index']['roots'][root] = 'repass'
                monitor.load_options(100)
                self.assertFalse(monitor.next_repass)
            for item in config['roots']:
                item['smb_index_after'] = 4600
            clock.return_value = 4599
            monitor.load_options(3699)
            self.assertFalse(monitor.next_repass)
            clock.return_value = 4600
            monitor.load_options(3700)
            self.assertEqual(monitor.next_repass, dict.fromkeys(roots, 3700))

    def test_remount_uses_existing_credentials_with_a_cooldown(self):
        root = 'smb://servidor/recurso'
        monitor = smb_index.SMBIndex()
        monitor.repasses[(root, ())] = True
        error = GLib.Error.new_literal(Gio.io_error_quark(), 'desmontado', Gio.IOErrorEnum.NOT_MOUNTED)
        with patch.object(smb_index, 'inventory', side_effect=error), \
                patch.object(smb_index.subprocess, 'run') as mount:
            monitor.list_one(100)
            monitor.list_one(110)
        mount.assert_called_once()
        self.assertEqual(mount.call_args.args[0], ['gio', 'mount', root])
        self.assertEqual(mount.call_args.kwargs['stdin'], smb_index.subprocess.DEVNULL)
        self.assertTrue(monitor.repasses[(root, ())])

    def test_only_committed_listing_may_prune_subtree(self):
        root = 'smb://servidor/recurso'
        folder = root + '/cambios'
        deleted = folder + '/eliminada'
        witness = root + '/testigo/sigue.txt'
        with TemporaryDirectory() as temporary, patch.object(engine, 'DATA', Path(temporary)):
            with engine.database() as conn:
                for uri, extension in ((deleted, engine.FOLDER_EXT), (deleted + '/anidado.txt', 'txt'), (witness, 'txt')):
                    conn.execute(engine.UPSERT_FILE, (root, uri, uri.rsplit('/', 1)[1], uri, extension, 1))
            smb_index.reconcile(root, folder+'/', {})
            with engine.search_database() as conn:
                self.assertEqual(conn.execute('SELECT path FROM files').fetchall(), [(witness,)])
