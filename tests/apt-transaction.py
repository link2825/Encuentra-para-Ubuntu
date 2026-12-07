import atexit
import fcntl
from functools import partial
import http.server
import ssl
import threading
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile

if len(sys.argv) != 3:
    raise SystemExit('Uso: fakeroot /usr/bin/python3 tests/apt-transaction.py PAQUETE_TEST4 PAQUETE_TEST1')

print('========== INICIO DEL RESULTADO ==========', flush=True)
atexit.register(print, '========== FIN DEL RESULTADO ==========')
src = Path(__file__).resolve().parents[1]
test4, test1 = (Path(value).resolve() for value in sys.argv[1:])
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
    subprocess.run(['dpkg', *dpkg_opts, '--install', test4], check=True)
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
        repo = temp / 'repo'
        subprocess.run([src / 'scripts/publish-apt', repo, fingerprint, test1], check=True, env=env)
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
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0),
                    partial(Handler, directory=str(repo)))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        config = script.apt_options(work, f'https://localhost:{server.server_port}', 'testing',
                                    repo / 'encuentra-archive-keyring.gpg')
        (temp / 'logs').mkdir()
        with config.open('a') as options:
            options.write(f'Acquire::https::CaInfo "{cert}";\n')
            options.write(f'Dir::Log "{temp}/logs";\n')
            options.write(f'Dir::State::status "{dpkg}/status";\n')
            options.write(f'Dir::State::extended_states "{temp}/extended_states";\n')
            for option in dpkg_opts:
                options.write(f'DPkg::Options:: "{option}";\n')

        def run(*command, apt_config=None):
            command = list(command)
            if command[0] == '/usr/bin/dpkg-query':
                command.insert(1, f'--admindir={dpkg}')
            elif command[0] == '/usr/bin/dpkg':
                command[1:1] = dpkg_opts
            elif apt_config != config:
                raise AssertionError(command)
            return subprocess.run(command, env=env | ({'APT_CONFIG': str(config)} if apt_config else {}),
                                  text=True, capture_output=True)

        script.run = run
        candidate = script.available_version(config, script.installed_version(), 'testing')
        assert candidate == '0.8.12~test1', candidate
        with (dpkg / 'lock-frontend').open('a') as lock:
            fcntl.lockf(lock, fcntl.LOCK_EX)
            try:
                script.upgrade(config, candidate, print)
                raise AssertionError('La instalación avanzó pese al bloqueo')
            except script.UpdateError as error:
                assert str(error) == 'apt_busy', error
            assert script.installed_version() == '0.8.11~test4'
        script.upgrade(config, candidate, print)
        assert script.installed_version() == '0.8.12~test1'
        print('APT autentica, respeta el bloqueo real de dpkg y completa la actualización TEST4 → TEST1.')
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        subprocess.run(['gpgconf', '--kill', 'gpg-agent'], env=env, check=False)
