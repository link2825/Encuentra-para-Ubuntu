"""Regressions for the 2026-12-26 audit of the index and the search window."""
import os
import sqlite3
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import engine
import gui_gtk4
import local_monitor
import search_metadata


class IndexTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'raiz'
        self.root.mkdir()
        data = Path(temporary.name) / 'datos'
        paths = patch.multiple(engine, DATA=data, CONFIG=data / 'config.json')
        paths.start()
        self.addCleanup(paths.stop)
        self.configure(self.root)

    def configure(self, *roots):
        engine.save({'roots': [{'path': str(root)} for root in roots]})

    def names(self):
        with engine.search_database() as conn:
            return {name for name, in conn.execute('SELECT name FROM files')}

    def lookup(self, text):
        return [row[0] for row in gui_gtk4.Encuentra.lookup(text, False)[0]]

    def test_unmounted_folder_keeps_its_index(self):
        file = self.root / 'nube.txt'
        file.touch()
        other = self.root / 'otro.txt'
        other.touch()
        engine.scan(force=True)
        other.unlink()
        engine.scan(force=True)
        self.assertEqual(self.names(), {'nube.txt'})
        file.unlink()
        engine.scan(force=True, local_only=True)
        self.assertEqual(self.names(), {'nube.txt'})
        with engine.search_database() as conn:
            self.assertTrue(conn.execute('SELECT status FROM scans').fetchone()[0].startswith('Parcial'))
        self.assertIsNone(engine.pending_local_roots())

    def test_name_outside_utf8_does_not_stop_scan_or_monitor(self):
        (self.root / 'a').mkdir()
        os.close(os.open(os.fsencode(self.root) + b'/a/mal\xf3.txt', os.O_CREAT))
        os.mkdir(os.fsencode(self.root) + b'/carpeta\xf3')
        (self.root / 'a/bien.txt').touch()
        engine.scan(force=True)
        self.assertEqual(self.names(), {'a', 'bien.txt'})
        with engine.search_database() as conn:
            self.assertEqual(conn.execute('SELECT status FROM scans').fetchone(), ('Actualizado',))
        monitor = local_monitor.LocalMonitor()
        monitor.start()
        try:
            self.assertTrue(monitor.ready.wait(4))
            os.close(os.open(os.fsencode(self.root) + b'/mal\xf3.txt', os.O_CREAT))
            (self.root / 'nuevo.txt').touch()
            deadline = time.monotonic() + 4
            while 'nuevo.txt' not in self.names():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.02)
        finally:
            monitor.close()

    def test_scan_commits_in_batches(self):
        for number in range(1200):
            (self.root / f'{number}.txt').touch()
        visible = []

        def progress(_done, _total, _path, _folder, count):
            if count == 1200 and not visible:
                visible.append(len(self.names()))

        engine.scan(force=True, progress=progress)
        self.assertEqual(visible, [1000])

    def test_metadata_does_not_wait_for_a_writer(self):
        (self.root / 'uno.txt').touch()
        engine.scan(force=True)
        info = gui_gtk4.Gio.File.new_for_path(str(self.root / 'uno.txt')).query_info(
            search_metadata.GIO_ATTRIBUTES, 0, None)
        with engine.database() as conn:
            conn.execute('DELETE FROM scans')
            started = time.monotonic()
            engine.remember_metadata(str(self.root / 'uno.txt'), False, info)
            self.assertLess(time.monotonic() - started, .1)

    def test_nested_and_retired_roots(self):
        nested = self.root / 'docs'
        nested.mkdir()
        (nested / 'unico.txt').touch()
        self.configure(self.root, nested)
        engine.scan(force=True)
        self.assertEqual(self.lookup('unico'), [str(nested / 'unico.txt')])
        self.configure(self.root)
        self.assertEqual(self.lookup('unico'), [str(nested / 'unico.txt')])
        self.configure()
        self.assertEqual(self.lookup('unico'), [])

    def test_plain_search_uses_the_name_index_and_can_be_cancelled(self):
        with engine.database() as conn:
            conn.executemany(engine.UPSERT_FILE, (
                (str(self.root), f'{self.root}/informe-{n}', f'informe-{n}', f'informe-{n}', '', 1)
                for n in range(20000)))
        plans = []
        search = engine.search

        def traced(conn, *args, **options):
            conn.set_trace_callback(plans.append)
            try:
                return search(conn, *args, **options)
            finally:
                conn.set_trace_callback(None)

        with patch.object(engine, 'search', side_effect=traced):
            self.assertEqual(len(self.lookup('inf')), 100)
        statement = next(plan for plan in plans if plan.startswith('SELECT f.path'))
        with engine.search_database() as conn:
            engine.search_index.Compiler(conn, {}, engine.technical_file)
            plan = ' '.join(row[3] for row in conn.execute('EXPLAIN QUERY PLAN ' + statement))
        self.assertIn('files_smart_name', plan)
        self.assertNotIn('TEMP B-TREE', plan)
        rows, _, more = gui_gtk4.Encuentra.lookup('zzz', False, 0, SimpleNamespace(is_set=lambda: True))
        self.assertEqual((rows, more), ([], False))


if __name__ == '__main__':
    unittest.main()
