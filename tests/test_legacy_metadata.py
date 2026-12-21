"""Size queries on a migrated 0.8.13-1 index with only the historical columns."""
from contextlib import closing
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packaging/usr/lib/encuentra'))
import engine
import search_metadata


class LegacyMetadata(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.local = self.data / 'library'
        self.local.mkdir()
        self.remote = 'smb://fixture.invalid/share'
        self.cfg = {'roots': [{'path': str(self.local)}, {'path': self.remote}], 'hide_technical': False}
        for name, value in [('DATA', self.data), ('CONFIG', self.data/'config.json')]:
            mock = patch.object(engine, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        engine.save(self.cfg)
        with closing(sqlite3.connect(self.data/'files.db')) as conn, conn:
            conn.executescript('''
                CREATE TABLE files(root TEXT,path TEXT,name TEXT,norm TEXT,ext TEXT,modified REAL);
                CREATE UNIQUE INDEX files_root_path ON files(root,path);
                CREATE INDEX files_date ON files(modified DESC);
                CREATE TABLE scans(root TEXT PRIMARY KEY,updated REAL,status TEXT);
            ''')
            for name, size in [
                ('a-4mb.mp4', 4_000_000), ('b-5mb.mp4', 5_000_000), ('c-5mib.mp4', 5_242_880),
                ('d-10mb.mp4', 10_000_000), ('e-100mb.mp4', 100_000_000),
                ('f-over.mkv', 1_000_000_001), ('g-zero.mp4', 0), ('h-missing.mp4', None),
                ('j-100mb-plus.mp4', 100_000_001), ('k-equal-gb.mkv', 1_000_000_000),
            ]:
                local_path = self.local / name
                if size is not None:
                    with local_path.open('wb') as file:
                        file.truncate(size)
                conn.execute('INSERT INTO files VALUES(?,?,?,?,?,?)',
                             (str(self.local), str(local_path), name, name, local_path.suffix[1:], 0 if size is None else 1))
            conn.execute('INSERT INTO files VALUES(?,?,?,?,?,?)',
                         (self.remote, self.remote+'/i-remote.mkv','i-remote.mkv','i-remote.mkv','mkv',1))
            conn.execute('INSERT INTO scans VALUES(?,?,?)', (str(self.local),1,'Actualizado'))

    def query(self, text):
        with engine.database() as conn:
            query = engine.interpret(text.removeprefix('ia '))[0]
            rows = engine.search(conn, self.cfg, query)
            return {row[1] for row in rows}

    def test_requested_filters_after_backfill_of_historical_index(self):
        self.assertEqual(self.query('ia videos mayores de 5 mb'), set())
        self.assertEqual(engine.backfill_local_metadata(batch_size=2), (9, True))
        tests = {
            'ia videos mayores de 5 mb': {'c-5mib.mp4','d-10mb.mp4','e-100mb.mp4','f-over.mkv',
                                         'j-100mb-plus.mp4','k-equal-gb.mkv'},
            'ia videos menores de 5 mb': {'a-4mb.mp4','g-zero.mp4'},
            'ia videos entre 5 y 100 mb': {'b-5mb.mp4','c-5mib.mp4','d-10mb.mp4','e-100mb.mp4'},
            'ia archivos mayores de 1 gb': {'f-over.mkv'},
            'ia mp4 mayores de 10 mb': {'e-100mb.mp4','j-100mb-plus.mp4'},
            'ia archivos vacíos': {'g-zero.mp4'},
            'ia size:=5MiB': {'c-5mib.mp4'},
            'ia size:=5MB': {'b-5mb.mp4'},
            'ia size:unknown': {'h-missing.mp4','i-remote.mkv'},
            'ia videos entre 5 mb y 10': {'b-5mb.mp4','c-5mib.mp4','d-10mb.mp4'},
        }
        for query, intended in tests.items():
            with self.subTest(query=query):
                self.assertEqual(self.query(query), intended)
        with engine.database() as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone(), ('ok',))
            self.assertEqual(conn.execute('SELECT count(*) FROM files').fetchone(), (11,))
            self.assertEqual(conn.execute('SELECT count(*) FROM scans').fetchone(), (1,))
        self.assertEqual(engine.backfill_local_metadata(), (0, True))

    def test_cancellation_resumes_without_overwriting_existing_sizes(self):
        with engine.database() as conn:
            conn.execute(search_metadata.WRITE_META,
                         (str(self.local),str(self.local/'a-4mb.mp4'),17,None,None,None,None,None,None,None))
        calls = 0
        def stop():
            nonlocal calls
            calls += 1
            return calls >= 5
        count, complete = engine.backfill_local_metadata(stop, batch_size=2)
        self.assertFalse(complete)
        self.assertGreaterEqual(count, 1)
        with engine.database() as conn:
            checkpoint = conn.execute('SELECT last_row FROM file_meta_migration').fetchone()[0]
        self.assertGreater(checkpoint, 0)
        self.assertTrue(engine.backfill_local_metadata(batch_size=2)[1])
        self.assertEqual(self.query('size:=17'), {'a-4mb.mp4'})

    def test_remote_metadata_reuses_one_existing_response(self):
        class Info:
            def has_attribute(self, key):
                return key in {'standard::size', 'time::created'}
            def get_attribute_uint64(self, key):
                return {'standard::size': 7_000_000,'time::created': 2}[key]
            get_attribute_string = get_attribute_uint32 = get_attribute_boolean = get_attribute_uint64
        self.query('ia videos')
        with patch.object(search_metadata.os, 'stat', wraps=search_metadata.os.stat) as stat:
            engine.remember_metadata(self.remote+'/i-remote.mkv', False, Info())
            self.assertTrue(all(not str(call.args[0]).startswith('smb:') for call in stat.call_args_list if call.args))
        self.assertIn('i-remote.mkv', self.query('videos mayores de 5 mb'))
        self.assertEqual(self.query('dc:unknown'), self.query('videos') - {'i-remote.mkv'})

    def test_old_modification_dates_and_unknown_under_negation(self):
        self.assertEqual(self.query('dm:unknown'), {'h-missing.mp4'})
        self.assertEqual(self.query('dc:unknown'), self.query('videos'))
        self.assertEqual(self.query('da:unknown'), self.query('videos'))
        self.assertNotIn('h-missing.mp4', self.query('not (dm:2026 o dc:2026)'))
        self.assertEqual(self.query('not dm:2026'), self.query('videos') - {'h-missing.mp4'})

    def test_unverified_mounts_and_symlink_parents_are_skipped(self):
        (self.local/'link').symlink_to(self.local, target_is_directory=True)
        inventory = search_metadata.LocalIndexStat({Path('/'): 'overlay', self.local/'mounted': 'cifs'})
        try:
            for path in (self.local/'link/a-4mb.mp4', self.local/'mounted/a.mp4'):
                self.assertIsNone(inventory.attributes(str(self.local), str(path), False))
            self.assertIsNone(inventory.attributes(self.remote, self.remote+'/i-remote.mkv', False))
        finally:
            inventory.close()
