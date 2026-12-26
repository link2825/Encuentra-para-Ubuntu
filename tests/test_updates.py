import fcntl
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'packaging/usr/lib/encuentra/encuentra-update'
loader = SourceFileLoader('updater', str(HELPER))
updater = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(updater)
updater.apt_pkg.init_system()


class UnitTests(unittest.TestCase):
    def test_channel_and_debian_order(self):
        seeds = ['0.8.12~test1', '0.8.12-beta2', '0.8.12-rc1',
                 '0.8.12-alpha2', '0.8.11-1', '0.8.12-2', '0.8.12-10']
        self.assertEqual(updater.newer_version(seeds, '0.8.12~test1', 'stable'), '0.8.12-10')
        self.assertEqual(updater.newer_version(['0.8.12-10'], '0.8.13', 'stable'), '')
        self.assertEqual(updater.newer_version(['0.8.12~test2'], '0.8.12~test1', 'testing'),
                         '0.8.12~test2')
        transition = ('0.8.14~test4-4', '0.8.14~test4-6', '0.8.14~test5', '0.8.14~test5+rc1')
        for previous, target in zip(transition, transition[1:]):
            self.assertEqual(updater.newer_version([target], previous, 'testing'), target)
            self.assertFalse(updater.allowed_version(target, 'stable'))
        self.assertEqual(updater.newer_version(['0.8.14'], transition[-1], 'stable'), '0.8.14')

    def test_schedule(self):
        self.assertFalse(updater.is_due(100000 + 86399, 100000, 24))
        self.assertTrue(updater.is_due(100000 + 86400, 100000, 24))
        self.assertTrue(updater.is_due(12, 100000, 24))

    def test_error_classification(self):
        for output, expected in (
            ('E: Could not get lock /var/lib/dpkg/lock-frontend', 'apt_busy'),
            ('Could not resolve archive.example', 'offline'),
            ('404 Not Found', 'repository'),
            ('Hash Sum mismatch', 'verification'),
            ('Connection timed out', 'timeout'),
            ('No space left on device', 'space'),
        ):
            with patch('sys.stderr'):
                self.assertEqual(updater.apt_failure(SimpleNamespace(stdout='', stderr=output),
                                                     'repository'), expected)

    def test_settings_and_index_lock(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            config = state / 'updates.json'
            keyring = state / 'test-key.gpg'
            lockfile = state / 'lock'
            keyring.touch()
            lockfile.touch()
            config.write_text('{"uri":"https://updates.example","channel":"stable"}')
            tick = SimpleNamespace(command='tick')
            with patch.multiple(updater, STATE=state, CONFIG=config, KEYRING=keyring, APP_LOCK=lockfile), \
                    patch.object(updater, 'inspect', return_value=([], {'version': '0.8.12'})) as check, \
                    patch.object(updater, 'installed_version', return_value='0.8.11~test4'), \
                    patch.object(updater, 'older_instance_running', return_value=False), \
                    patch.object(updater, 'upgrade') as upgrade:
                disabled = updater.DEFAULTS | {'automatic_check': False}
                updater.update(tick, disabled, {})
                check.assert_not_called()
                self.assertEqual(json.loads((state / 'status.json').read_text())['status'], 'disabled')
                no_install = updater.DEFAULTS | {'automatic_install': False}
                status = {}
                updater.update(tick, no_install, status)
                self.assertEqual(status['status'], 'available')
                upgrade.assert_not_called()
                status = {}
                def simulated_download(options, candidate, record, **actions):
                    actions['before_install']()

                upgrade.side_effect = simulated_download
                with lockfile.open() as app, patch.object(updater, 'time') as clock:
                    fcntl.flock(app, fcntl.LOCK_SH)
                    clock.time.return_value = 200000
                    clock.monotonic.side_effect = [0, 56]
                    updater.update(tick, updater.DEFAULTS, status)
                    self.assertEqual(status['status'], 'deferred')
                    self.assertTrue(status['verified'])
                    downloads = upgrade.call_count
                    clock.time.return_value = 200000 + 899
                    updater.update(tick, updater.DEFAULTS, status)
                    self.assertEqual((upgrade.call_count, status['status'], status['pending']),
                                     (downloads, 'deferred', '0.8.12'))
                    clock.time.return_value = 200000 + 900
                    clock.monotonic.side_effect = [0, 56]
                    updater.update(tick, updater.DEFAULTS, status)
                    self.assertEqual(upgrade.call_count, downloads + 1)
                updater.update(SimpleNamespace(command='request', version='0.8.11'),
                               updater.DEFAULTS, status)
                self.assertEqual(status['status'], 'changed')

    def test_probe_dispatch_never_needs_root(self):
        with patch.object(updater.os, 'getuid', return_value=1000), \
                patch('sys.argv', ['encuentra-update', 'probe']), \
                patch.object(updater, 'probe', return_value=0) as probe:
            self.assertEqual(updater.main(), 0)
            probe.assert_called_once()

    def test_concurrent_worker_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            with (state / 'worker.lock').open('a') as worker:
                fcntl.flock(worker, fcntl.LOCK_EX)
                with patch.object(updater, 'STATE', state), \
                        patch.object(updater.os, 'getuid', return_value=0), \
                        patch('sys.argv', ['encuentra-update', 'tick']), \
                        patch.object(updater, 'update') as update:
                    self.assertEqual(updater.main(), 75)
                    update.assert_not_called()

    def test_plan_refuses_other_changes(self):
        plan = ('Inst encuentra [0.8.11] (0.8.12 Encuentra)\n'
                'Conf encuentra (0.8.12 Encuentra)\nConf legacy (1 Local)\n')
        empty = SimpleNamespace(returncode=0, stdout='', stderr='')
        with patch.object(updater, 'run',
                          side_effect=[empty, SimpleNamespace(returncode=0, stdout=plan, stderr='')]):
            with self.assertRaisesRegex(updater.UpdateError, 'installation_error'):
                updater.upgrade(None, '0.8.12', self.fail)


class AptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.root.chmod(0o755)
        gnupg = cls.root / 'gnupg'
        gnupg.mkdir(mode=0o700)
        cls.env = os.environ | {'GNUPGHOME': str(gnupg), 'LC_ALL': 'C'}
        cls.addClassCleanup(subprocess.run, ['gpgconf', '--kill', 'gpg-agent'], env=cls.env)
        gpg = ['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '']
        subprocess.run([*gpg, '--quick-generate-key', 'Encuentra fixture', 'ed25519', 'cert,sign', '1d'],
                       env=cls.env, check=True, capture_output=True)
        keys = subprocess.check_output([*gpg, '--with-colons', '--list-keys'], env=cls.env, text=True)
        fingerprint = next(line.split(':')[9] for line in keys.splitlines() if line.startswith('fpr:'))
        packages = []
        for version in ('0.8.10-2', '0.8.12-1', '0.8.20~test1-4', '0.8.20~test1+rc1'):
            build = cls.root / 'package' / 'DEBIAN'
            build.mkdir(parents=True, exist_ok=True)
            (build / 'control').write_text(
                f'Package: encuentra\nVersion: {version}\nArchitecture: all\n'
                'Maintainer: Fixture <fixture@example.invalid>\nDescription: Test fixture\n')
            output = cls.root / f'{version}.deb'
            subprocess.run(['dpkg-deb', '--root-owner-group', '--build', build.parent, output], check=True,
                           capture_output=True)
            packages.append(output)
        metadata = cls.root / 'metadata'
        metadata.mkdir()
        version = '0.8.12-1'
        (metadata / f'{version}.json').write_text(json.dumps({
            'version': version, 'published': '2026-12-07T09:00:00Z',
            'url': 'https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.12',
            'sections': [{'title': 'Mejoras', 'items': ['Novedad firmada']}],
        }))
        cls.archive = cls.root / 'repository'
        cls.fingerprint = fingerprint
        publish = subprocess.run([ROOT / 'scripts/publish-apt', cls.archive, fingerprint, *packages],
                                 env=cls.env | {'APT_RELEASE_METADATA': str(metadata)},
                                 text=True, capture_output=True)
        if publish.returncode:
            raise AssertionError(publish.stdout + publish.stderr)
        cls.keyring = cls.archive / 'encuentra-archive-keyring.gpg'

    def options(self, channel, archive=None, keyring=None):
        work = Path(tempfile.mkdtemp(dir=self.root))
        return updater.apt_options(work, f'file:{archive or self.archive}', channel, keyring or self.keyring)

    def test_authenticated_selection_and_channel_isolation(self):
        self.assertEqual(updater.available_version(self.options('stable'), '0.8.11~test4', 'stable'),
                         '0.8.12-1')
        self.assertEqual(updater.available_version(self.options('stable'), '0.8.13', 'stable'), '')
        self.assertEqual(updater.available_version(self.options('testing'), '0.8.12-1', 'testing'),
                         '0.8.20~test1+rc1')
        self.assertEqual([entry['version'] for entry in updater.catalog(self.options('testing'), 'testing')],
                         ['0.8.20~test1+rc1', '0.8.20~test1-4'])

    def test_authenticated_release_notes_and_missing_history(self):
        stable = updater.catalog(self.options('stable'), 'stable')
        self.assertEqual([entry['version'] for entry in stable], ['0.8.12-1', '0.8.10-2'])
        self.assertEqual(stable[0]['notes'][0]['items'], ['Novedad firmada'])
        self.assertGreater(stable[0]['size'], 0)
        self.assertEqual(stable[0]['published'], '2026-12-07T09:00:00+00:00')
        self.assertEqual(stable[1]['notes'], [])
        self.assertEqual(updater.catalog(self.options('testing'), 'testing')[0]['notes'], [])

    def test_expired_metadata(self):
        bad = self.root / 'expired'
        shutil.copytree(self.archive, bad)
        release = bad / 'dists/stable/Release'
        lines = release.read_text().splitlines()
        lines[0] = 'Valid-Until: Mon, 01 Jan 2001 00:00:00 +0000'
        release.write_text('\n'.join(lines) + '\n')
        subprocess.run(['gpg', '--batch', '--yes', '--local-user', self.fingerprint,
                        '--clearsign', '--output', release.with_name('InRelease'), release],
                       env=self.env, capture_output=True, check=True)
        with self.assertRaisesRegex(updater.UpdateError, 'signature'):
            updater.catalog(self.options('stable', bad), 'stable')

    def test_manipulated_notes_index(self):
        import gzip
        bad = self.root / 'manipulated-notes'
        shutil.copytree(self.archive, bad)
        package_index = bad / 'dists/stable/main/binary-all/Packages'
        source = package_index.read_bytes()
        replacement = source.replace(b'Novedad firmada', b'Novedad alterada')
        self.assertNotEqual(source, replacement)
        package_index.write_bytes(replacement)
        package_index.with_suffix('.gz').write_bytes(gzip.compress(replacement))
        with self.assertRaisesRegex(updater.UpdateError, 'verification'):
            updater.catalog(self.options('stable', bad), 'stable')

    def test_invalid_signature(self):
        bad = self.root / 'broken-signature'
        shutil.copytree(self.archive, bad)
        signed = bad / 'dists/stable/InRelease'
        signed.write_bytes(signed.read_bytes().replace(b'Origin: Encuentra', b'Origin: Alterado'))
        with self.assertRaisesRegex(updater.UpdateError, 'signature'):
            updater.available_version(self.options('stable', bad), '0.8.11~test4', 'stable')

    def test_missing_repository(self):
        with self.assertRaisesRegex(updater.UpdateError, 'repository'):
            updater.available_version(self.options('stable', self.root / 'missing'), '0.8.11~test4', 'stable')

    def test_download_authenticity_and_tampering(self):
        broken = self.root / 'broken-package'
        shutil.copytree(self.archive, broken)
        path = broken / 'pool/stable/encuentra_0.8.12-1_all.deb'
        # Keep the size unchanged so APT must verify the cryptographic digest.
        payload = path.read_bytes()
        path.write_bytes(payload[:-1] + bytes([payload[-1] ^ 1]))
        target = self.root / 'download'
        target.mkdir()
        for archive, accepted in ((self.archive, True), (broken, False)):
            config = self.options('stable', archive)
            self.assertEqual(updater.available_version(config, '0.8.11~test4', 'stable'), '0.8.12-1')
            fetched = subprocess.run(['apt-get', 'download', 'encuentra=0.8.12-1'], cwd=target,
                                     env=self.env | {'APT_CONFIG': str(config)}, text=True, capture_output=True)
            if accepted:
                self.assertEqual(fetched.returncode, 0, fetched.stdout + fetched.stderr)
                (target / 'encuentra_0.8.12-1_all.deb').unlink()
            else:
                self.assertNotEqual(fetched.returncode, 0)
                self.assertIn('Hash Sum mismatch', fetched.stderr)


if __name__ == '__main__':
    unittest.main()
