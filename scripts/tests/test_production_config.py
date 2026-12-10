import copy
import json
from pathlib import Path
import runpy
import re
import shlex
import shutil
import subprocess
import tempfile
import tarfile
import unittest
from unittest.mock import patch

from production_fixtures import external_config, OVERRIDE

ROOT = Path(__file__).resolve().parents[2]
CONFIG = runpy.run_path(str(ROOT / 'scripts/production-config.py'))


class ProductionConfigTests(unittest.TestCase):
    def test_modes_are_read_without_executing_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '.env'
            for value, expected in [('', 'standalone'), ('# missing\n', 'standalone'),
                                    ('EASY_PAINTER_DATABASE_MODE=\n', 'standalone'),
                                    (' export EASY_PAINTER_DATABASE_MODE = "external" # shared\n', 'external')]:
                path.write_text(value)
                self.assertEqual(CONFIG['database_mode'](path), expected)
            for value in ['external\nEASY_PAINTER_DATABASE_MODE=standalone',
                          '$(touch forbidden)', 'external junk', 'invalid']:
                path.write_text('EASY_PAINTER_DATABASE_MODE=' + value)
                with self.assertRaises(ValueError):
                    CONFIG['database_mode'](path)
            self.assertFalse((Path(tmp) / 'forbidden').exists())

    def test_external_network_is_checked_without_logging_subprocess_errors(self):
        config = external_config()
        with patch.object(CONFIG['subprocess'], 'run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, 'true\n', '')
            CONFIG['validate_external'](config, copy.deepcopy(config))
            self.assertEqual(run.call_args.args[0][:3], ['docker', 'network', 'inspect'])
            for result in [subprocess.CompletedProcess([], 1, '', 'do-not-print'),
                           subprocess.CompletedProcess([], 0, 'false\n', '')]:
                run.return_value = result
                with self.assertRaises(ValueError):
                    CONFIG['validate_external'](config, config)

    def test_invalid_external_candidates_fail_before_network_inspection(self):
        changes = [
            lambda c: c['services'].update(postgres={'image': 'postgres:16'}),
            lambda c: c['services'].update(other_database={'image': 'postgres:17'}),
            lambda c: c['services']['migrate']['environment'].update(FLYWAY_URL='jdbc:postgresql://postgres:5432/project'),
            lambda c: c['services']['worker']['environment'].update(DATABASE_URL='postgresql://other:secret@database.example.invalid/project'),
            lambda c: c['services']['migrate']['environment'].update(FLYWAY_PASSWORD='different'),
            lambda c: c['networks']['project-db'].update(name='another-project'),
            lambda c: c['networks'].update(other={'name': 'other-project', 'external': True}),
            lambda c: c['services']['nginx']['networks'].update({'project-db': None}),
            lambda c: c['services']['api'].update(network_mode='host'),
            lambda c: c['services']['migrate'].update(depends_on={'postgres': {}}),
        ]
        with patch.object(CONFIG['subprocess'], 'run') as run:
            for change in changes:
                candidate = external_config()
                change(candidate)
                with self.subTest(change=changes.index(change)), self.assertRaises(ValueError):
                    CONFIG['validate_external'](external_config(), candidate)
            run.assert_not_called()

    @unittest.skipUnless(shutil.which('docker'), 'Docker Compose CLI is not installed')
    def test_real_compose_merges_host_reset_override_without_starting_services(self):
        # config does not contact a Docker daemon, create containers or access production.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '.env').write_text('POSTGRES_DB=project\nPOSTGRES_USER=project\nPOSTGRES_PASSWORD=do-not-print\n'
                                      'DATABASE_URL=postgresql+psycopg://project:do-not-print@database.example.invalid:5432/project\n'
                                      'MINIO_ROOT_USER=storage\nMINIO_ROOT_PASSWORD=do-not-print\nMINIO_BUCKET=media\n')
            override = root / 'compose.shared-postgres.yml'
            override.write_text(OVERRIDE)
            result = subprocess.run(['docker', 'compose', '--project-directory', str(root), '--env-file', str(root / '.env'),
                                     '-f', str(ROOT / 'deploy/compose.yml'), '-f', str(override), 'config', '--format', 'json'],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            rendered = json.loads(result.stdout)
            with patch.object(CONFIG['subprocess'], 'run') as run:
                run.return_value = subprocess.CompletedProcess([], 0, 'true\n', '')
                CONFIG['validate_external'](rendered, copy.deepcopy(rendered))
            self.assertNotIn('postgres', rendered['services'])
            self.assertEqual(override.read_text(), OVERRIDE)

    def test_ci_bundle_contains_the_deployment_validator(self):
        workflow = (ROOT / '.github/workflows/container-images.yml').read_text()
        files = shlex.split(re.search(r'tar -czf - (.+?) \| ssh', workflow)[1])
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / 'bundle.tar.gz'
            subprocess.run(['tar', '-czf', str(bundle), *files], cwd=ROOT, check=True, capture_output=True)
            with tarfile.open(bundle) as archive:
                names = archive.getnames()
                self.assertTrue({'scripts/deploy-production.sh', 'scripts/production-config.py', 'deploy/compose.yml'} <= set(names))
                self.assertFalse(any(Path(name).name in ('.env', 'compose.shared-postgres.yml', 'compose.sh', 'database.sh') for name in names))
