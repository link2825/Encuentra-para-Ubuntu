import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import search_metadata
import update_client

MOUNTS = [
    '10 0 8:1 / / rw - ext4 /dev/sda1 rw',
    r'11 10 0:50 / /ntfs\040disk rw - fuseblk /dev/nvme0n1p3 rw',
    '12 10 0:51 / /other rw - fuseblk /dev/unknown rw',
    '13 10 0:52 / /nas rw - cifs //server/share rw',
    '14 10 0:53 / /sync rw - fuse.rclone provider: rw',
    '15 10 0:54 / /custom rw - fuse.custom tool rw',
    '16 10 0:55 / /ntfs-bind rw - fuseblk /dev/nvme0n1p3 rw',
]


class Test4Tests(unittest.TestCase):
    def test_mount_table(self):
        probed = []
        def probe(source):
            probed.append(source)
            return source == '/dev/nvme0n1p3'
        mounts = search_metadata.parse_mounts(MOUNTS, probe)
        self.assertEqual(probed, ['/dev/nvme0n1p3', '/dev/unknown'])
        self.assertEqual(engine.root_kind('/ntfs disk/test', mounts), 'local')
        self.assertEqual(engine.root_kind('/nas/test', mounts), 'remote')
        self.assertEqual(engine.root_kind('/sync/test', mounts), 'remote')
        self.assertEqual(engine.root_kind('/custom/test', mounts), 'unknown')
        self.assertEqual(engine.root_kind('/other/test', mounts), 'unknown')
        self.assertTrue(search_metadata.nonlocal_mount(Path('/other/test'), mounts))
        self.assertFalse(search_metadata.nonlocal_mount(Path('/ntfs disk/test'), mounts))

    def test_block_device_identification(self):
        device = Path('/dev/nvme0n1p3')
        block = SimpleNamespace(st_mode=stat.S_IFBLK)
        output = subprocess.CompletedProcess([], 0, stdout='{"blockdevices":[{"type":"part","fstype":"ntfs"}]}')
        with patch.object(Path, 'resolve', return_value=device), patch.object(Path, 'stat', return_value=block), \
                patch.object(search_metadata.subprocess, 'run', return_value=output) as command:
            self.assertTrue(search_metadata.ntfs_block_device('/dev/disk/by-uuid/example'))
            self.assertEqual(command.call_args.args[0][-1], str(device))
            output.stdout = '{"blockdevices":[{"type":"loop","fstype":"ntfs"}]}'
            self.assertFalse(search_metadata.ntfs_block_device(str(device)))
            output.stdout = '{"blockdevices":[{"type":"part","fstype":"ext4"}]}'
            self.assertFalse(search_metadata.ntfs_block_device(str(device)))
        with patch.object(Path, 'resolve', return_value=device), \
                patch.object(Path, 'stat', return_value=SimpleNamespace(st_mode=stat.S_IFREG)):
            self.assertFalse(search_metadata.ntfs_block_device(str(device)))

    def test_mixed_index_coverage_and_queries(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            config = data / 'config.json'
            local = data / 'local'
            local.mkdir()
            (local / 'Informe.final.pdf').write_text('data')
            (local / 'Informe.folder').mkdir()
            remote = 'smb://fixtures/share'
            with patch.multiple(engine, DATA=data, CONFIG=config):
                engine.save({'roots': [{'path': str(local)}, {'path': remote}]})
                self.assertTrue(engine.scan(force=True, local_only=True))
                with engine.database() as db:
                    db.execute('INSERT INTO files VALUES(?,?,?,?,?,?)',
                               (remote, remote+'/Informe.pdf', 'Informe.pdf', 'informe.pdf', 'pdf', 0))
                    for expression in ('exact:stem:Informe.final ext:pdf',
                                       'nombre-sin-extension:final longitud-nombre:>12',
                                       'ext:pdf name-length:17',
                                       'ext:pdf full-path-length:>30 !exact:stem:Informe',
                                       'ext:pdf path:len:>30 !exact:stem:Informe',
                                       'ext:pdf directorio-padre:"'+str(local)+'"'):
                        result = engine.search(db, engine.settings(), engine.interpret(expression)[0])
                        self.assertEqual([Path(item[0]).name for item in result], ['Informe.final.pdf'], expression)
                overview = engine.IndexOverview()
                try:
                    stats = overview.read()
                    self.assertEqual(stats['groups']['local'], [1, 1, 1])
                    self.assertEqual(stats['groups']['remote'], [1, 0, 0])
                    self.assertIsNotNone(stats['updated'])
                    engine.save({'roots': [{'path': str(local)}]})
                    stats = overview.read()
                    self.assertNotIn('remote', stats['groups'])
                    self.assertEqual(stats['groups']['removed'], [1, 0, 0])
                    with engine.search_database() as db:
                        self.assertEqual(db.execute('SELECT count(*) FROM files WHERE root=?', (remote,)).fetchone(), (1,))
                    engine.save({'roots': [{'path': str(local)}, {'path': remote}]})
                    self.assertEqual(overview.read()['groups']['remote'], [1, 0, 0])
                finally:
                    overview.close()

    def test_resume_stops_at_root_boundaries(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            config = data / 'config.json'
            first, second = (data / part for part in ('first', 'second'))
            first.mkdir()
            second.mkdir()
            for root in (first, second):
                (root / 'file').touch()
            with patch.multiple(engine, DATA=data, CONFIG=config):
                engine.save({'roots': [{'path': str(first)}, {'path': str(second)}]})
                def interrupt_after_first(done, *_):
                    if done:
                        raise KeyboardInterrupt
                with self.assertRaises(KeyboardInterrupt):
                    engine.scan(force=True, local_only=True, progress=interrupt_after_first)
                self.assertEqual(engine.pending_local_roots()['roots'], [str(second)])
                self.assertTrue(engine.scan(local_only=True, resume=True))
                self.assertIsNone(engine.pending_local_roots())
                self.assertEqual(engine.index_overview()['groups']['local'], [2, 0, 2])

    def test_full_index_prunes_retired_roots_and_preserves_configured_unavailable_roots(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            retired = 'smb://fixtures/retirado'
            unavailable = str(data / 'desmontado')
            with patch.multiple(engine, DATA=data, CONFIG=data / 'config.json'):
                with engine.database() as db:
                    for root in (retired, unavailable):
                        path = root + '/archivo.txt'
                        db.execute(engine.UPSERT_FILE, (root, path, 'archivo.txt', 'archivo.txt', 'txt', 0))
                        db.execute('INSERT INTO file_meta(root,path,size) VALUES (?,?,?)', (root, path, 7))
                        db.execute('INSERT INTO scans VALUES (?,?,?)', (root, 0, 'Actualizado'))

                self.assertTrue(engine.scan(prune_retired=True))
                self.assertTrue(engine.index_overview()['groups']['removed'])
                engine.save({'roots': [{'path': unavailable}]})
                self.assertTrue(engine.scan(local_only=True, prune_retired=True))
                self.assertEqual(engine.index_overview()['groups']['removed'], [1, 0, 1])
                self.assertTrue(engine.scan(force=True, prune_retired=True))
                with engine.search_database() as db:
                    for table in ('files', 'file_meta', 'scans'):
                        self.assertEqual(db.execute(f'SELECT root FROM {table}').fetchall(), [(unavailable,)])
                self.assertNotIn('removed', engine.index_overview()['groups'])

    def test_stale_origin_cannot_supply_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'config.json'
            path.write_text('{"channel":"testing","uri":"https://127.0.0.1:8040"}')
            active = {'status':'available', 'channel':'testing', 'installed':'0.8.14~test4',
                      'available':'0.8.14~test7', 'repository':'https://127.0.0.1:8030', 'checked':20}
            view = lambda: None
            view.version = '0.8.14~test4'
            view.probe_result = active | {'channel':'stable', 'checked':30}
            with patch.object(update_client, 'REPOSITORY_CONFIG', path), patch.object(update_client, 'get_status', return_value=active):
                state = update_client.UpdatesGroup.state(view)
            self.assertEqual(state['channel'], 'testing')
            self.assertNotIn('available', state)

    def test_partial_local_scan_preserves_index_until_successful_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            root = data / 'local'
            root.mkdir()
            readable = root / 'permanece.txt'
            removed = root / 'eliminado.txt'
            readable.write_text('datos que deben seguir en el índice')
            removed.touch()
            with patch.multiple(engine, DATA=data, CONFIG=data / 'config.json'):
                engine.save({'roots': [{'path': str(root)}]})
                self.assertTrue(engine.scan(force=True, local_only=True))
                removed.unlink()
                added = root / 'nuevo.txt'
                added.touch()
                attributes = search_metadata.local_attributes

                def fail_once(path, *args):
                    if Path(path) == readable:
                        raise PermissionError('fallo temporal simulado')
                    return attributes(path, *args)

                with patch.object(search_metadata, 'local_attributes', side_effect=fail_once):
                    self.assertTrue(engine.scan(force=True, local_only=True))
                with engine.database() as db:
                    paths = {row[0] for row in db.execute('SELECT path FROM files')}
                    self.assertEqual(paths, {str(readable), str(removed), str(added)})
                    self.assertEqual(db.execute('SELECT size FROM file_meta WHERE path=?',
                                                (str(readable),)).fetchone(), (readable.stat().st_size,))
                    self.assertTrue(db.execute('SELECT status FROM scans').fetchone()[0].startswith('Parcial:'))
                self.assertEqual(engine.pending_local_roots()['roots'], [str(root)])
                self.assertTrue(engine.scan(local_only=True, resume=True))
                with engine.database() as db:
                    self.assertEqual({row[0] for row in db.execute('SELECT path FROM files')},
                                     {str(readable), str(added)})
                    self.assertIsNone(db.execute('SELECT size FROM file_meta WHERE path=?',
                                                 (str(removed),)).fetchone())
                    self.assertEqual(db.execute('SELECT status FROM scans').fetchone(), ('Actualizado',))
                self.assertIsNone(engine.pending_local_roots())

    def test_forced_local_scan_ignores_recent_run_and_preserves_nested_nas(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            local = data / 'local'
            nas = local / 'montaje-remoto'
            nas.mkdir(parents=True)
            (nas / 'intacto.txt').write_text('fuera del recorrido')
            mounts = {Path('/'): 'ext4', nas: 'cifs'}
            with patch.multiple(engine, DATA=data/'db', CONFIG=data/'db'/'config.json'), \
                    patch.object(search_metadata, 'mount_points', return_value=mounts):
                engine.save({'roots': [{'path': str(local)}, {'path': 'smb://fixture/remoto'}]})
                assert engine.scan(force=True, local_only=True)
                with engine.database() as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM files').fetchone(), (0,))
                    db.execute(engine.UPSERT_FILE,
                               (str(local), str(nas/'anterior.txt'), 'anterior.txt', 'anterior.txt', 'txt', 0))
                for number in range(10):
                    (local / f'nuevo-{number}.txt').touch()
                reports = []
                self.assertTrue(engine.scan(force=True, local_only=True, report=lambda *args: reports.append(args)))
                self.assertEqual(reports, [(1, 0)])
                with engine.database() as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM files WHERE name LIKE ?', ('nuevo-%',)).fetchone(), (10,))
                    self.assertEqual(db.execute('SELECT name FROM files WHERE path LIKE ?', (str(nas)+'/%',))
                                     .fetchall(), [('anterior.txt',)])
