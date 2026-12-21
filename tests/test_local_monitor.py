import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import engine
import local_monitor


class LocalMonitorTests(unittest.TestCase):
    def test_create_rename_and_delete_ten_real_files_without_monitoring_smb(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            root = folder / 'local'
            root.mkdir()
            index = folder / 'index'
            remote = 'smb://no-visitar.invalid/carpeta'
            with patch.multiple(engine, DATA=index, CONFIG=index / 'config.json'):
                engine.save({'roots': [{'path': str(root) + '/'}, {'path': remote}]})
                with engine.database() as conn:
                    conn.execute(engine.UPSERT_FILE, (remote, remote + '/intacto', 'intacto', 'intacto', '', 0))
                with patch.object(local_monitor.LocalMonitor, 'watch_tree',
                                  autospec=True, side_effect=local_monitor.LocalMonitor.watch_tree) as watch:
                    monitor = local_monitor.LocalMonitor()
                    monitor.start()
                    try:
                        self.assertTrue(monitor.ready.wait(4))
                        self.assertEqual([call.args[1] for call in watch.call_args_list], [root])
                        self.assertEqual(set(monitor.roots), {root})
                        initial = [root / f'nuevo-{number}.txt' for number in range(10)]
                        renamed = [root / f'final-{number}.txt' for number in range(10)]
                        for label, tasks, paths in (
                            ('altas', [lambda path=path: path.write_text('prueba') for path in initial], initial),
                            ('renombres', [lambda old=old, new=new: old.rename(new)
                                           for old, new in zip(initial, renamed)], renamed),
                            ('borrados', [path.unlink for path in renamed], []),
                        ):
                            started = time.monotonic()
                            for task in tasks:
                                task()
                            expected = {str(path) for path in paths}
                            deadline = started + 4
                            while True:
                                with engine.search_database() as conn:
                                    files = {row[0] for row in conn.execute(
                                        'SELECT path FROM files WHERE root=?', (str(root) + '/',))}
                                    metadata = {row[0] for row in conn.execute(
                                        'SELECT path FROM file_meta WHERE root=? AND size IS NOT NULL',
                                        (str(root) + '/',))}
                                    self.assertEqual(conn.execute('SELECT name FROM files WHERE root=?',
                                                                  (remote,)).fetchone(), ('intacto',))
                                if files == metadata == expected:
                                    break
                                self.assertLess(time.monotonic(), deadline, (label, files, metadata))
                                time.sleep(.01)
                            print(f'{label}: 10 cambios en {(time.monotonic() - started)*1000:.1f} ms', flush=True)
                    finally:
                        monitor.close()
