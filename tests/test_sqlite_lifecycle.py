"""Regressions for the index connections retained between refreshes."""
import gc
import os
import sqlite3
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packaging/usr/lib/encuentra'))
import engine
import gui_gtk4


class SQLiteLifecycleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        data = patch.object(engine, 'DATA', self.data)
        config = patch.object(engine, 'CONFIG', self.data / 'config.json')
        data.start()
        config.start()
        self.addCleanup(data.stop)
        self.addCleanup(config.stop)
        with engine.database() as conn:
            conn.execute('INSERT INTO files VALUES (?, ?, ?, ?, ?, ?)',
                         ('/lab', '/lab/muestra.txt', 'muestra.txt', 'muestra.txt', 'txt', 0))
        engine.save({'roots': [{'path': '/lab'}]})
        gc.collect()
        if gc.isenabled():
            gc.disable()
            self.addCleanup(gc.enable)
        self.addCleanup(gc.collect)

    def sqlite_descriptors(self):
        count = 0
        for fd in Path('/proc/self/fd').iterdir():
            try:
                count += os.readlink(fd).startswith(str(self.data / 'files.db'))
            except FileNotFoundError:
                continue
        return count

    def test_index_refresh_closes_connections(self):
        before = self.sqlite_descriptors()
        coverage = engine.IndexOverview()
        view = SimpleNamespace(scan_progress_path=self.data / 'progress', index_coverage=coverage)
        try:
            for _ in range(40):
                status, running, overview, pending = gui_gtk4.Encuentra.index_summary(view, detailed=True)
                self.assertEqual(status, 'Índice disponible')
                self.assertFalse(running)
                self.assertEqual(pending, 0)
                self.assertEqual(sum(values[0] for values in overview['groups'].values()), 1)
        finally:
            coverage.close()
        self.assertEqual(self.sqlite_descriptors(), before)

    def test_coverage_reuses_snapshot_and_detects_external_write(self):
        coverage = engine.IndexOverview()
        self.addCleanup(coverage.close)
        with patch.object(engine, 'summarize_index', wraps=engine.summarize_index) as summarize:
            self.assertEqual(sum(counts[0] for counts in coverage.read()['groups'].values()), 1)
            coverage.read()
            self.assertEqual(summarize.call_count, 1)
            with engine.database() as writer:
                writer.execute('INSERT INTO files VALUES (?, ?, ?, ?, ?, ?)',
                               ('/lab', '/lab/nuevo.txt', 'nuevo.txt', 'nuevo.txt', 'txt', 0))
            self.assertEqual(sum(counts[0] for counts in coverage.read()['groups'].values()), 2)
            self.assertEqual(summarize.call_count, 2)

    def test_search_migrates_legacy_index_and_then_opens_read_only(self):
        with engine.database() as db:
            db.execute('PRAGMA user_version=0')
            db.execute('DROP TABLE file_meta')
        result, _, _ = gui_gtk4.Encuentra.lookup('muestra', False)
        self.assertEqual(len(result), 1)
        with patch.object(engine, 'database') as writable, engine.search_database() as db:
            self.assertTrue(engine.index_schema_current(db))
            self.assertEqual(db.execute('SELECT count(*) FROM file_meta').fetchone(), (0,))
            with self.assertRaisesRegex(sqlite3.OperationalError, 'readonly'):
                db.execute('DELETE FROM files')
            writable.assert_not_called()

    def test_search_opens_fresh_index_and_reads_during_write(self):
        with tempfile.TemporaryDirectory() as empty, patch.object(engine, 'DATA', Path(empty)):
            with engine.search_database() as reader:
                self.assertEqual(reader.execute('SELECT count(*) FROM files').fetchone(), (0,))
        with engine.database() as writer:
            writer.execute('DELETE FROM files')
            result, _, _ = gui_gtk4.Encuentra.lookup('muestra', False)
            self.assertEqual(len(result), 1)
        result, _, _ = gui_gtk4.Encuentra.lookup('muestra', False)
        self.assertEqual(result, [])

    def test_search_closes_connections(self):
        before = self.sqlite_descriptors()
        for _ in range(40):
            rows, _, _ = gui_gtk4.Encuentra.lookup('muestra', False)
            self.assertEqual(rows[0][0], '/lab/muestra.txt')
        observed = self.sqlite_descriptors()
        self.assertEqual(observed, before, f'Búsqueda: {before} → {observed} FD SQLite')


    def test_transaction_rolls_back_and_closes_on_error(self):
        before = self.sqlite_descriptors()
        with self.assertRaisesRegex(RuntimeError, 'abortada'):
            with engine.database() as conn:
                conn.execute('DELETE FROM files')
                raise RuntimeError('operación abortada')
        self.assertEqual(self.sqlite_descriptors(), before)
        with engine.database() as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM files').fetchone(), (1,))
        self.assertEqual(self.sqlite_descriptors(), before)


if __name__ == '__main__':
    unittest.main()
