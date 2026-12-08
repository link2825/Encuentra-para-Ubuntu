"""Regressions for the index connections retained between refreshes."""
import gc
import os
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
        view = SimpleNamespace(scan_progress_path=self.data / 'progress')
        for _ in range(40):
            self.assertIn('1 elementos', gui_gtk4.Encuentra.index_summary(view))
        observed = self.sqlite_descriptors()
        self.assertEqual(observed, before, f'Índice: {before} → {observed} FD SQLite')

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
