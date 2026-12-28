"""Exercise AIL's Valkey configurations without using a running deployment."""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import redis


ROOT = Path(__file__).resolve().parents[1]
VALKEY = os.environ.get('AIL_VALKEY') or str(ROOT / 'valkey' / 'src')
SEARCH_PATH = os.pathsep.join((VALKEY, os.environ['PATH']))
SERVER = shutil.which('valkey-server', path=SEARCH_PATH)
CLI = shutil.which('valkey-cli', path=SEARCH_PATH)


class TestValkeyUpgrade(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = Path(directory.name)
        self.log = home / 'steps'
        self.builder = home / 'update/bin/Update_Valkey.sh'
        self.builder.parent.mkdir(parents=True)
        self.builder.write_text('echo build >> "$AIL_HOME/steps"\n')
        (home / 'bin').mkdir()
        (home / 'bin/LAUNCH.sh').write_text('echo "$*" >> "$AIL_HOME/steps"\n')
        # Isolate the existing OCR, archive and PDF installation steps.
        (home / 'bin/bash').symlink_to('/bin/bash')
        (home / 'bin/grep').symlink_to(shutil.which('grep'))
        (home / 'bin/7zz').symlink_to('/bin/true')
        python = home / 'AILENV/bin/python'
        python.parent.mkdir(parents=True)
        self.activate = python.parent / 'activate'
        self.activate.write_text('export AIL_REDIS="$AIL_HOME/redis/src"\n')
        python.write_text('#!/bin/bash\nif [[ $1 == */v7.3/Update.py ]]; then echo version >> "$AIL_HOME/steps"; fi\n')
        python.chmod(0o700)
        self.env = dict(AIL_HOME=str(home), AIL_BIN=str(home / 'bin'), AIL_FLASK='flask', AIL_KVROCKS='kvrocks', PATH=str(home / 'bin'))
        self.command = ['/bin/bash', str(ROOT / 'update/v7.3/Update.sh')]

    def test_stop_redis_before_build_and_record_version_last(self):
        self.env['AIL_REDIS'] = 'redis/src'
        subprocess.run(self.command, env=self.env, check=True)
        self.assertEqual(self.log.read_text().splitlines(), [
            '-ks --stopLegacyRedis', 'build', '--launchValkeyVerify', '-lkv', 'version'
        ])

    def test_reuse_installed_valkey_without_redis_environment(self):
        directory = Path(self.env['AIL_HOME']) / 'valkey/src'
        directory.mkdir(parents=True)
        for binary in ('valkey-server', 'valkey-cli'):
            (directory / binary).symlink_to('/bin/true')
        subprocess.run(self.command, env=self.env, check=True)
        self.assertNotIn('build', self.log.read_text().splitlines())

    def test_upgrade_adds_valkey_to_existing_environment_once(self):
        subprocess.run(self.command, env=self.env, check=True)
        subprocess.run(self.command, env=self.env, check=True)
        self.assertEqual(self.activate.read_text().count('export AIL_VALKEY='), 1)
        command = ['/bin/bash', '-c', '. "$AIL_HOME/AILENV/bin/activate" && echo "$AIL_VALKEY"']
        self.assertEqual(subprocess.check_output(command, env=self.env, text=True).strip(), self.env['AIL_HOME'] + '/valkey/src')

    def test_upgrade_preserves_custom_valkey_path(self):
        original = 'export AIL_VALKEY=/opt/valkey/bin\n'
        self.activate.write_text(original)
        subprocess.run(self.command, env=self.env, check=True)
        self.assertEqual(self.activate.read_text(), original)

    def test_failed_build_does_not_restart_or_record_version(self):
        self.builder.write_text('exit 1\n')
        self.assertNotEqual(subprocess.run(self.command, env=self.env).returncode, 0)
        self.assertEqual(self.log.read_text().splitlines(), ['-ks --stopLegacyRedis'])

    def test_failed_readiness_check_does_not_record_version(self):
        launcher = Path(self.env['AIL_BIN']) / 'LAUNCH.sh'
        launcher.write_text('[[ $1 != --launchValkeyVerify ]]\n')
        self.assertNotEqual(subprocess.run(self.command, env=self.env).returncode, 0)
        self.assertNotIn('version', self.log.read_text().splitlines())


@unittest.skipUnless(SERVER and CLI, 'Build Valkey with update/bin/Update_Valkey.sh first')
class TestValkey(unittest.TestCase):
    def test_in_memory_servers(self):
        for port, old_filename in ((6379, 'dump.rdb'), (6380, 'dump2.rdb'), (6381, 'dump3.rdb')):
            with self.subTest(port=port), tempfile.TemporaryDirectory() as directory:
                config = ROOT / 'configs' / f'{port}.conf'
                self.assertIn(f'port {port}', config.read_text().splitlines())
                # Valkey would fail startup if it tried to read this as an RDB.
                old_dump = Path(directory) / old_filename
                old_dump.write_bytes(b'old cache')
                socket = os.path.join(directory, 'valkey.sock')
                command = [SERVER, str(config), '--port', '0', '--unixsocket', socket]
                with subprocess.Popen(command, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as server:
                    try:
                        for _ in range(100):
                            if server.poll() is not None:
                                self.fail(server.stdout.read().decode())
                            if os.path.exists(socket):
                                break
                            time.sleep(0.05)
                        self.assertEqual(subprocess.check_output([CLI, '-s', socket, 'PING'], timeout=5), b'PONG\n')
                        with redis.Redis(unix_socket_path=socket, db=2, decode_responses=True) as client:
                            self.assertIn('valkey_version', client.info('server'))
                            self.assertEqual(client.config_get('save')['save'], '')
                            self.assertEqual(client.config_get('appendonly')['appendonly'], 'no')
                            client.rpush('queue', 'item')
                            self.assertEqual(client.lpop('queue'), 'item')
                        subprocess.run([CLI, '-s', socket, 'SHUTDOWN'], check=True, timeout=5)
                        self.assertEqual(server.wait(timeout=5), 0)
                        self.assertEqual(old_dump.read_bytes(), b'old cache')
                        self.assertEqual(list(Path(directory).glob('*.rdb')), [old_dump])
                    finally:
                        if server.poll() is None:
                            server.kill()
