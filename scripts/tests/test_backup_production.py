"""Run the real backup entry point and rsync against local synthetic services.

SSH is replaced with a local process bridge; no network or production access.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from production_fixtures import OVERRIDE

SCRIPT = Path(__file__).resolve().parents[1] / 'backup-production.sh'


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.remote = self.root / 'production'
        self.remote.mkdir()
        self.backups = self.root / 'backups'
        self.tools = self.root / 'bin'
        self.tools.mkdir()
        self.log = self.root / 'commands'
        self.key = self.root / 'fake-ssh-key'
        self.key.touch()
        self.env = {
            **os.environ, 'PATH': f'{self.tools}:{os.environ["PATH"]}',
            'EASY_PAINTER_REMOTE_HOST': 'backup@source.invalid',
            'EASY_PAINTER_REMOTE_APP_DIR': str(self.remote),
            'EASY_PAINTER_SSH_KEY': str(self.key),
            'EASY_PAINTER_BACKUP_ROOT': str(self.backups),
            'EASY_PAINTER_MIN_FREE_KB': '0', 'EASY_PAINTER_KEEP_SNAPSHOTS': '2',
            'MOCK_LOG': str(self.log), 'MOCK_FAIL': '',
            'MOCK_TIMESTAMP': '2026-12-10T090000Z',
        }
        # The production script requires GNU filesystem tools. Use Homebrew's
        # actual equivalents on macOS, rather than mocking their behavior.
        for name in ('find', 'stat', 'du', 'mv'):
            gnu = shutil.which('g' + name)
            if gnu:
                (self.tools / name).symlink_to(gnu)
        self.write_tool('ssh', '''#!/usr/bin/env python3
import os, subprocess, sys
args = sys.argv[1:]
if '--server' in args:
    command = args[args.index('--server') - 1:]
else:
    command = ['bash', '-c', args[-1]]
with open(os.environ['MOCK_LOG'], 'a') as log:
    log.write('SSH ' + ' '.join(command) + '\\n')
if os.environ['MOCK_FAIL'] and os.environ['MOCK_FAIL'] in ' '.join(command):
    sys.exit(1)
sys.exit(subprocess.run(command).returncode)
''')
        self.write_tool('docker', '''#!/usr/bin/env bash
set -euo pipefail
printf 'DOCKER %s\\n' "$*" >> "$MOCK_LOG"
case "$*" in
  *pg_dump*) printf '%s' "${MOCK_ARCHIVE-complete mock archive}" ;;
  *pg_restore*) [[ "$(cat)" == 'complete mock archive' ]] ;;
esac
''')
        real_date = shutil.which('date')
        self.write_tool('date', '#!/usr/bin/env python3\nimport os, sys\n'
                        "if sys.argv[1:] == ['-u', '+%Y-%m-%dT%H%M%SZ']:\n"
                        "    print(os.environ['MOCK_TIMESTAMP'])\nelse:\n"
                        f"    os.execv({real_date!r}, [{real_date!r}, *sys.argv[1:]])\n")
        self.configure()

    def write_tool(self, name, content):
        path = self.tools / name
        path.write_text(content)
        path.chmod(0o700)

    def configure(self, external=False, engine='rustfs'):
        (self.remote / '.env').write_text('SECRET=do-not-print\n' +
                                         ('EASY_PAINTER_DATABASE_MODE="external" # shared\n' if external else ''))
        (self.remote / 'compose.yml').write_text('synthetic compose\n')
        (self.remote / 'compose.shared-postgres.yml').write_text(OVERRIDE)
        wrapper = self.remote / 'compose.sh'
        wrapper.write_text('#!/usr/bin/env bash\nexec docker compose -f compose.yml -f compose.shared-postgres.yml "$@"\n')
        wrapper.chmod(0o700)
        helper = self.remote / 'database.sh'
        helper.write_text('''#!/usr/bin/env bash
set -euo pipefail
printf 'DATABASE %s\\n' "$1" >> "$MOCK_LOG"
case "$1" in
  ready) echo 1 ;;
  dump) printf '%s' "${MOCK_ARCHIVE-complete mock archive}" ;;
  verify) [[ "$(cat)" == 'complete mock archive' ]] ;;
  *) exit 2 ;;
esac
''')
        helper.chmod(0o700)
        storage = self.remote / 'data' / engine
        (storage / 'bucket').mkdir(parents=True, exist_ok=True)
        (storage / 'bucket/image').write_bytes(b'synthetic image')
        (storage / f'.{engine}.sys/tmp').mkdir(parents=True, exist_ok=True)
        (storage / f'.{engine}.sys/tmp/unfinished').write_bytes(b'partial upload')
        self.env['EASY_PAINTER_STORAGE_ENGINE'] = engine

    def run_backup(self, fail='', timestamp='2026-12-10T090000Z', archive='complete mock archive'):
        result = subprocess.run(['bash', str(SCRIPT)], env={**self.env, 'MOCK_FAIL': fail, 'MOCK_TIMESTAMP': timestamp, 'MOCK_ARCHIVE': archive},
                                text=True, capture_output=True)
        self.assertNotIn('do-not-print', result.stdout + result.stderr)
        return result

    def latest(self):
        return (self.backups / 'latest').resolve()

    def test_standalone_backup_publishes_verified_archive_and_excludes_partial_uploads(self):
        result = self.run_backup()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        latest = self.latest()
        self.assertEqual((latest / 'database/easy_painter.dump').read_bytes(), b'complete mock archive')
        self.assertIn('database_mode=standalone', (latest / 'manifest.txt').read_text())
        check = subprocess.run(['sha256sum', '-c', 'easy_painter.dump.sha256'], cwd=latest / 'database', capture_output=True)
        self.assertEqual(check.returncode, 0)
        self.assertTrue((latest / 'rustfs/bucket/image').is_file())
        self.assertFalse((latest / 'rustfs/.rustfs.sys/tmp/unfinished').exists())
        commands = self.log.read_text()
        self.assertLess(commands.index('pg_restore'), commands.index('/data/rustfs/'))
        self.assertFalse((self.backups / '.backup.lock').exists())

    def test_external_backup_uses_helpers_and_saves_server_configuration(self):
        self.configure(external=True)
        result = self.run_backup()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        latest = self.latest()
        commands = self.log.read_text()
        self.assertNotIn('exec -T postgres', commands)
        self.assertIn('./compose.sh exec -T rustfs', commands)
        self.assertLess(commands.index('DATABASE verify'), commands.index('/data/rustfs/'))
        self.assertIn('database_mode=external', (latest / 'manifest.txt').read_text())
        for name in ('.env', 'compose.yml', 'compose.shared-postgres.yml', 'compose.sh', 'database.sh'):
            self.assertEqual((latest / 'config' / name).read_bytes(), (self.remote / name).read_bytes())
            self.assertEqual((latest / 'config' / name).stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.remote / 'compose.shared-postgres.yml').read_text(), OVERRIDE)

    def test_failures_preserve_previous_latest_and_do_not_publish_partial_snapshot(self):
        self.configure(external=True)
        self.assertEqual(self.run_backup().returncode, 0)
        previous = self.latest()
        for index, fail in enumerate(('database.sh ready', 'database.sh dump', 'database.sh verify',
                                      str(self.remote / 'compose.shared-postgres.yml'), str(self.remote / 'data/rustfs/'))):
            with self.subTest(fail=fail):
                result = self.run_backup(fail=fail, timestamp=f'2026-12-10T0900{index + 1:02d}Z')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.latest(), previous)
                completed = [p for p in (self.backups / 'snapshots').iterdir() if not p.name.startswith('.')]
                self.assertEqual(completed, [previous])
                self.assertFalse((self.backups / '.backup.lock').exists())

    def test_missing_external_override_or_helper_fails_before_dump(self):
        self.configure(external=True)
        for name in ('compose.shared-postgres.yml', 'database.sh'):
            path = self.remote / name
            path.rename(path.with_suffix(path.suffix + '.saved'))
            result = self.run_backup(timestamp='2026-12-10T090001Z' if name == 'database.sh' else '2026-12-10T090000Z')
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn('DATABASE dump', self.log.read_text())
            self.assertFalse((self.backups / 'latest').exists())
            path.with_suffix(path.suffix + '.saved').rename(path)

    def test_incremental_snapshots_use_real_hard_links_and_keep_two_completed_snapshots(self):
        for index in range(3):
            result = self.run_backup(timestamp=f'2026-12-10T09000{index}Z')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        snapshots = sorted(p for p in (self.backups / 'snapshots').iterdir() if not p.name.startswith('.'))
        self.assertEqual(len(snapshots), 2)
        self.assertEqual((snapshots[0] / 'rustfs/bucket/image').stat().st_ino,
                         (snapshots[1] / 'rustfs/bucket/image').stat().st_ino)
        self.assertEqual(self.latest(), snapshots[-1])

    def test_existing_lock_is_preserved_when_another_backup_is_running(self):
        lock = self.backups / '.backup.lock'
        lock.mkdir(parents=True)
        self.assertEqual(self.run_backup().returncode, 0)
        self.assertTrue(lock.is_dir())
        self.assertFalse(self.log.exists())

    def test_empty_or_corrupt_archive_never_becomes_latest(self):
        self.configure(external=True)
        for index, archive in enumerate(('', 'truncated archive')):
            result = self.run_backup(archive=archive, timestamp=f'2026-12-10T09000{index}Z')
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((self.backups / 'latest').exists())
            self.assertNotIn('/data/rustfs/', self.log.read_text())

    def test_legacy_minio_backup_keeps_its_separate_storage_tree(self):
        self.configure(engine='minio')
        result = self.run_backup()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.latest() / 'minio/bucket/image').is_file())
        self.assertFalse((self.latest() / 'rustfs').exists())
        self.assertIn('/minio/health/live', self.log.read_text())
