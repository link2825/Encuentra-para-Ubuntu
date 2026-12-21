import atexit
import fcntl
from functools import partial
import http.server
import ssl
import threading
import importlib.machinery
import importlib.util
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time

if len(sys.argv) != 3:
    raise SystemExit('Uso: fakeroot /usr/bin/python3 tests/apt-transaction.py PAQUETE_ANTERIOR PAQUETE_CANDIDATO')

print('========== INICIO DEL RESULTADO ==========', flush=True)
atexit.register(print, '========== FIN DEL RESULTADO ==========')
src = Path(__file__).resolve().parents[1]
previous, artifact = (Path(value).resolve() for value in sys.argv[1:])

def deb_version(path):
    return subprocess.check_output(['dpkg-deb', '-f', path, 'Version'], text=True).strip()

previous_version, target_version = deb_version(previous), deb_version(artifact)
test_version = re.fullmatch(r'(.+[~-]test)(\d+)', target_version)
if not test_version:
    raise SystemExit('El paquete candidato debe pertenecer al canal de pruebas.')
broken_version = test_version[1] + str(int(test_version[2]) + 1)
loader = importlib.machinery.SourceFileLoader('update', str(src / 'packaging/usr/lib/encuentra/encuentra-update'))
script = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(script)
script.apt_pkg.init_system()

with tempfile.TemporaryDirectory() as temporary:
    temp = Path(temporary)
    temp.chmod(0o755)
    root = temp / 'root'
    dpkg = root / 'var/lib/dpkg'
    (dpkg / 'info').mkdir(parents=True)
    (root / 'etc').mkdir()
    (root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
    (root / 'etc/group').write_text('root:x:0:\n')
    records = []
    for dep in ('python3', 'python3-gi', 'gir1.2-gtk-4.0', 'gir1.2-adw-1', 'apt',
                'python3-apt', 'pkexec', 'libnotify-bin', 'systemd', 'init-system-helpers'):
        records.append(f'Package: {dep}\nStatus: install ok installed\nArchitecture: all\n'
                       'Version: 99\nMaintainer: Fixture <fixture@example.invalid>\nDescription: Fixture\n')
        (dpkg / 'info' / f'{dep}.list').touch()
        (dpkg / 'info' / f'{dep}.md5sums').touch()
    (dpkg / 'status').write_text('\n'.join(records))
    dpkg_opts = (f'--root={root}', f'--log={temp}/dpkg.log', '--force-script-chrootless')
    subprocess.run(['dpkg', *dpkg_opts, '--install', previous], check=True)
    gnupg = temp / 'gnupg'
    gnupg.mkdir(mode=0o700)
    env = os.environ | {'GNUPGHOME': str(gnupg), 'LC_ALL': 'C'}
    server = None
    try:
        subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '',
                        '--quick-generate-key', 'Encuentra fixture', 'ed25519', 'cert,sign', '1d'],
                       check=True, env=env, capture_output=True)
        keys = subprocess.check_output(['gpg', '--with-colons', '--list-keys'], env=env, text=True)
        fingerprint = next(line.split(':')[9] for line in keys.splitlines() if line.startswith('fpr:'))
        web_root = temp / 'www'
        web_root.mkdir()
        repo = web_root / 'working'
        subprocess.run([src / 'scripts/publish-apt', repo, fingerprint, previous, artifact], check=True, env=env)
        repo.chmod(0o755)
        work = temp / 'work'
        work.mkdir()
        cert = temp / 'localhost.pem'
        key = temp / 'localhost.key'
        subprocess.run(['openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '1',
                        '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
                        '-keyout', key, '-out', cert], check=True, capture_output=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        class Handler(http.server.SimpleHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def copyfile(self, source, target):
                if self.path.endswith('.deb'):
                    while data := source.read(32768):
                        target.write(data)
                        target.flush()
                        time.sleep(.06)
                else:
                    super().copyfile(source, target)
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0),
                    partial(Handler, directory=str(web_root)))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        (temp / 'logs').mkdir()

        def options_for(workdir, archive):
            config_file = script.apt_options(
                workdir, f'https://localhost:{server.server_port}/{archive.name}', 'testing',
                repo / 'encuentra-archive-keyring.gpg',
            )
            with config_file.open('a') as options:
                options.write(f'Acquire::https::CaInfo "{cert}";\n')
                options.write(f'Dir::Log "{temp}/logs";\n')
                options.write(f'Dir::State::status "{dpkg}/status";\n')
                options.write(f'Dir::State::extended_states "{temp}/extended_states";\n')
                for option in dpkg_opts:
                    options.write(f'DPkg::Options:: "{option}";\n')
            return config_file

        config = options_for(work, repo)

        def run(*command, apt_config=None, cwd=None):
            command = list(command)
            if command[0] == '/usr/bin/dpkg-query':
                command.insert(1, f'--admindir={dpkg}')
            elif command[0] == '/usr/bin/dpkg':
                command[1:1] = dpkg_opts
            elif command[0] != '/usr/bin/dpkg-deb' and apt_config != config:
                raise AssertionError(command)
            return subprocess.run(command, env=env | ({'APT_CONFIG': str(config)} if apt_config else {}),
                                  text=True, capture_output=True, cwd=cwd)

        script.run = run
        candidate = script.available_version(config, script.installed_version(), 'testing')
        assert candidate == target_version, candidate
        metadata = script.catalog(config, 'testing')
        assert metadata[0]['version'] == target_version and metadata[0]['notes']
        assert script.installed_version() == previous_version
        with (dpkg / 'lock-frontend').open('a') as lock:
            fcntl.lockf(lock, fcntl.LOCK_EX)
            try:
                script.upgrade(config, candidate, print)
                raise AssertionError('La instalación avanzó pese al bloqueo')
            except script.UpdateError as error:
                assert str(error) == 'apt_busy', error
            assert script.installed_version() == previous_version
        records = []
        def record(stage, **details):
            records.append((stage, details))
            print(stage, details)

        old = next((entry for entry in metadata if entry['version'] == previous_version), None)
        script.upgrade(config, candidate, record, selected=metadata[0], previous=old)
        assert any(0 < step['downloaded'] < step['total']
                   for stage, step in records if stage == 'downloading'), records
        assert any(stage == 'verifying' and step['downloaded'] == metadata[0]['size'] for stage, step in records)
        assert script.installed_version() == target_version
        print(f'APT autentica, respeta el bloqueo real de dpkg y completa {previous_version} → {target_version}.')

        broken_source = temp / 'broken-source'
        subprocess.run(['dpkg-deb', '-R', artifact, broken_source], check=True)
        control = broken_source / 'DEBIAN/control'
        control.write_text(control.read_text().replace(f'Version: {target_version}\n', f'Version: {broken_version}\n', 1))
        postinst = broken_source / 'DEBIAN/postinst'
        postinst.write_text('#!/bin/sh\nprintf "%s\\n" "Fallo intencional de la prueba" >&2\nexit 42\n')
        broken_deb = temp / 'broken.deb'
        subprocess.run(['dpkg-deb', '--root-owner-group', '--build', broken_source, broken_deb], check=True)
        broken_repo = web_root / 'broken'
        subprocess.run([src / 'scripts/publish-apt', broken_repo, fingerprint, artifact, broken_deb], check=True, env=env)
        broken_repo.chmod(0o755)
        broken_work = temp / 'broken-work'
        broken_work.mkdir()
        config = options_for(broken_work, broken_repo)
        candidate = script.available_version(config, script.installed_version(), 'testing')
        assert candidate == broken_version, candidate
        metadata = script.catalog(config, 'testing')
        try:
            script.upgrade(config, candidate, record, selected=metadata[0], previous=metadata[1])
            raise AssertionError('La instalación con postinst defectuoso fue aceptada')
        except script.UpdateError as error:
            assert str(error) == 'recovered', error
        audit = run('/usr/bin/dpkg', '--audit')
        assert not audit.stdout.strip(), audit.stdout + audit.stderr
        assert script.installed_version() == target_version
        print(f'La recuperación automática autenticó y restauró {target_version} tras el fallo de postinst.')
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        subprocess.run(['gpgconf', '--kill', 'gpg-agent'], env=env, check=False)
