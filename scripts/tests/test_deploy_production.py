"""Exercise rollout ordering and failures without Docker or production credentials."""
import os
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from production_fixtures import external_config, OVERRIDE

SCRIPT = Path(__file__).resolve().parents[1] / 'deploy-production.sh'

class DeploymentTests(unittest.TestCase):
    def run_deploy(self, tag='v0.20.3', fail='', external=False, missing='', change=None, mutate=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            deploy = root / 'production'
            deploy.mkdir()
            (deploy / '.env').write_text('IMAGE_TAG=v0.20.2\nSECRET=do-not-print\n' +
                                        ('EASY_PAINTER_DATABASE_MODE=external\n' if external else ''))
            (deploy / 'compose.yml').write_text('old compose')
            if external:
                (deploy / 'compose.shared-postgres.yml').write_text(OVERRIDE)
                (deploy / 'compose.sh').write_text('#!/usr/bin/env bash\nexit 0\n')
                (deploy / 'compose.sh').chmod(0o700)
                (deploy / 'database.sh').write_text('''#!/usr/bin/env bash
set -euo pipefail
printf 'database:%s\\n' "$1" >> "$MOCK_LOG"
[[ "$MOCK_FAIL" != "database:$1" ]] || exit 1
case "$1" in
  ready) echo 1 ;;
  dump)
    printf 'mock dump'
    if [[ "$MOCK_MUTATE" == true ]]; then printf '# concurrent edit\\n' >> compose.shared-postgres.yml; fi
    ;;
  verify) [[ "$(cat)" == 'mock dump' ]] ;;
  *) exit 2 ;;
esac
''')
                (deploy / 'database.sh').chmod(0o700)
                if missing:
                    (deploy / missing).unlink()
            current = external_config()
            (root / 'current.json').write_text(json.dumps(current))
            if change:
                change(current)
            (root / 'candidate.json').write_text(json.dumps(current))
            tools = root / 'bin'
            tools.mkdir()
            for name, body in {
                'docker': '''printf '%s\\n' "$*" >> "$MOCK_LOG"
if [[ -n "$MOCK_FAIL" && "$*" == *"$MOCK_FAIL"* ]]; then exit 1; fi
if [[ "$*" == 'network inspect '* ]]; then echo true; fi
if [[ "$*" == *'config --format json'* ]]; then
  if [[ "$*" == *"$MOCK_BUNDLE_BASE"* ]]; then cat "$MOCK_CANDIDATE"; else cat "$MOCK_CURRENT"; fi
fi
if [[ "$*" == *pg_dump* ]]; then printf 'mock dump'; fi
if [[ "$*" == *pg_restore* ]]; then cat >/dev/null; fi
''',
                'flock': 'exit 0\n',
                'sleep': 'exit 0\n',
            }.items():
                path = tools / name
                path.write_text('#!/usr/bin/env bash\n' + body)
                path.chmod(0o700)
            log = root / 'commands'
            result = subprocess.run(['bash', str(SCRIPT), tag, str(deploy)], env={**os.environ, 'PATH': f'{tools}:{os.environ["PATH"]}', 'MOCK_LOG': str(log), 'MOCK_FAIL': fail,
                                    'MOCK_CURRENT': str(root / 'current.json'), 'MOCK_CANDIDATE': str(root / 'candidate.json'),
                                    'MOCK_MUTATE': 'true' if mutate else 'false',
                                    'MOCK_BUNDLE_BASE': str(SCRIPT.parents[1] / 'deploy/compose.yml')}, text=True, capture_output=True)
            self.assertNotIn('do-not-print', result.stdout + result.stderr)
            self.assertEqual(list(deploy.glob('.deploy-preflight.*')), [])
            if external and missing != 'compose.shared-postgres.yml':
                self.assertEqual((deploy / 'compose.shared-postgres.yml').read_text(), OVERRIDE + ('# concurrent edit\n' if mutate else ''))
            if external and result.returncode == 0:
                snapshot = next((deploy / 'backups').iterdir())
                for name in ('compose.shared-postgres.yml', 'compose.sh', 'database.sh'):
                    self.assertEqual((snapshot / name).read_bytes(), (deploy / name).read_bytes())
                    self.assertEqual((snapshot / name).stat().st_mode & 0o777, 0o600)
                self.assertEqual((snapshot / 'database-mode').read_text(), 'external\n')
            return result, log.read_text() if log.exists() else '', (deploy / '.env').read_text(), list((deploy / 'backups').glob('*/database.dump'))

    def test_success_backs_up_before_stopping_and_migrates_before_starting(self):
        result, commands, env, backups = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--project-directory', commands)
        self.assertLess(commands.index('pg_restore'), commands.index('stop -t 30'))
        self.assertLess(commands.index('run --rm migrate'), commands.index('up -d --wait'))
        self.assertIn('IMAGE_TAG=v0.20.3', env)
        self.assertEqual(len(backups), 1)
        self.assertNotIn('do-not-print', result.stdout + result.stderr)

    def test_pull_or_backup_failure_preserves_live_configuration(self):
        for fail in ['pull', 'pg_restore']:
            with self.subTest(fail=fail):
                result, commands, env, _ = self.run_deploy(fail=fail)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('stop -t', commands)
                self.assertIn('IMAGE_TAG=v0.20.2', env)

    def test_migration_failure_does_not_start_application_or_roll_back_schema(self):
        result, commands, _, _ = self.run_deploy(fail='run --rm migrate')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('up -d --wait', commands)
        self.assertIn('No automatic schema rollback', result.stderr)

    def test_older_and_invalid_tags_do_not_touch_docker(self):
        for tag in ['v0.20.1', 'main', 'v1.2.3; echo secret']:
            result, commands, env, _ = self.run_deploy(tag=tag)
            self.assertEqual(commands, '')
            self.assertIn('IMAGE_TAG=v0.20.2', env)

    def test_external_success_uses_helpers_and_override_for_every_compose_call(self):
        result, commands, env, backups = self.run_deploy(external=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('exec -T postgres', commands)
        self.assertLess(commands.index('database:ready'), commands.index(' pull'))
        self.assertLess(commands.index(' pull'), commands.index('-connectRetries=0 info'))
        self.assertLess(commands.index('-connectRetries=0 info'), commands.index('database:dump'))
        self.assertLess(commands.index('database:verify'), commands.index('stop -t 30'))
        self.assertLess(commands.index('run --rm migrate'), commands.index('up -d --wait'))
        for command in commands.splitlines():
            if command.startswith('compose '):
                self.assertIn('compose.shared-postgres.yml', command)
        self.assertIn('IMAGE_TAG=v0.20.3', env)
        self.assertEqual(len(backups), 1)

    def test_missing_external_files_do_not_pull_stop_or_overwrite(self):
        for missing in ('compose.shared-postgres.yml', 'database.sh', 'compose.sh'):
            with self.subTest(missing=missing):
                result, commands, env, _ = self.run_deploy(external=True, missing=missing)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(commands, '')
                self.assertIn('IMAGE_TAG=v0.20.2', env)

    def test_external_preflight_or_backup_failure_does_not_stop_services(self):
        for fail in ('network inspect', 'database:ready', 'pull', '-connectRetries=0 info', 'database:dump', 'database:verify'):
            with self.subTest(fail=fail):
                result, commands, env, _ = self.run_deploy(external=True, fail=fail)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('stop -t', commands)
                self.assertIn('IMAGE_TAG=v0.20.2', env)

    def test_external_invalid_candidate_does_not_pull_or_stop(self):
        result, commands, env, _ = self.run_deploy(external=True, change=lambda c: c['services'].update(postgres={}))
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(' pull', commands)
        self.assertNotIn('stop -t', commands)
        self.assertIn('IMAGE_TAG=v0.20.2', env)

    def test_external_migration_failure_keeps_override_and_does_not_restart(self):
        result, commands, _, _ = self.run_deploy(external=True, fail='run --rm migrate')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('up -d --wait', commands)
        self.assertIn('No automatic schema rollback', result.stderr)

    def test_override_changed_during_preflight_is_preserved_and_services_keep_running(self):
        result, commands, env, _ = self.run_deploy(external=True, mutate=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('stop -t', commands)
        self.assertIn('IMAGE_TAG=v0.20.2', env)
        self.assertIn('changed during preflight', result.stderr)

if __name__ == '__main__':
    unittest.main()
