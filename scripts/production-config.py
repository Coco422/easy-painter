#!/usr/bin/env python3
"""Read deployment mode and check rendered Compose without logging credentials."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from urllib.parse import unquote, urlsplit


class ConfigurationError(ValueError):
    """An operator-facing message containing no configuration values."""


def database_mode(path):
    values = []
    for line in Path(path).read_text().splitlines():
        match = re.match(r'^\s*(?:export\s+)?EASY_PAINTER_DATABASE_MODE\s*=(.*)$', line)
        if match:
            parts = shlex.split(match[1], comments=True)
            if len(parts) > 1:
                raise ConfigurationError('Invalid database mode.')
            values.append(parts[0] if parts else '')
    if len(values) > 1:
        raise ConfigurationError('Duplicate database mode.')
    mode = (values[0] if values else '') or 'standalone'
    if mode not in ('standalone', 'external'):
        raise ConfigurationError('Database mode must be standalone or external.')
    return mode


def endpoint(value, jdbc=False):
    if jdbc:
        if not value.startswith('jdbc:postgresql://'):
            raise ConfigurationError('Flyway must use PostgreSQL.')
        value = value[5:]
    url = urlsplit(value)
    if url.scheme.split('+')[0] not in ('postgresql', 'postgres'):
        raise ConfigurationError('Database must use PostgreSQL.')
    if not url.hostname or url.hostname in ('postgres', 'localhost', '127.0.0.1', '::1') or not url.path.strip('/'):
        raise ConfigurationError('External database endpoint is required.')
    return url, (url.hostname, url.port or 5432, unquote(url.path))


def external_networks(config):
    return {key: value['name'] for key, value in config.get('networks', {}).items()
            if value.get('external') is True}


def validate_external(current, candidate):
    required = {'api', 'worker', 'dispatcher', 'migrate'}
    expected_networks = external_networks(current)
    if len(expected_networks) != 1 or external_networks(candidate) != expected_networks:
        raise ConfigurationError('Keep exactly the existing project database network.')
    for config in (current, candidate):
        services = config['services']
        if 'postgres' in services or not required <= services.keys():
            raise ConfigurationError('External mode must remove postgres and retain application services.')
        app_url = services['api']['environment']['DATABASE_URL']
        parsed, target = endpoint(app_url)
        if not parsed.username or not parsed.password:
            raise ConfigurationError('Project database credentials are required.')
        flyway = services['migrate']['environment']
        if any(flyway[key] != current['services']['migrate']['environment'][key]
               for key in ('FLYWAY_URL', 'FLYWAY_USER', 'FLYWAY_PASSWORD')):
            raise ConfigurationError('A release must not change the Flyway connection.')
        if endpoint(flyway['FLYWAY_URL'], jdbc=True)[1] != target:
            raise ConfigurationError('Flyway and the application must use the same database.')
        if (flyway['FLYWAY_USER'], flyway['FLYWAY_PASSWORD']) != (unquote(parsed.username), unquote(parsed.password)):
            raise ConfigurationError('Flyway must use the project database credentials.')
        for name, service in services.items():
            if re.search(r'(?:^|/)postgres(?=[:@]|$)', service.get('image', '')):
                raise ConfigurationError('External mode must not start a local PostgreSQL container.')
            attached = set(service.get('networks', {})) & expected_networks.keys()
            if service.get('network_mode') or ('postgres' in service.get('depends_on', {})):
                raise ConfigurationError('Unexpected network mode or local database dependency.')
            if attached != (set(expected_networks) if name in required else set()):
                raise ConfigurationError('Only database clients may join the project database network.')
            if name in required:
                previous = current['services'][name]
                if set(service.get('networks', {})) != set(previous.get('networks', {})):
                    raise ConfigurationError('Database client networks must remain unchanged.')
                if name != 'migrate' and service['environment']['DATABASE_URL'] != app_url:
                    raise ConfigurationError('All application services must use the same database.')
        if app_url != current['services']['api']['environment']['DATABASE_URL']:
            raise ConfigurationError('A release must not change the database connection.')
    for network in expected_networks.values():
        result = subprocess.run(['docker', 'network', 'inspect', network, '--format', '{{.Internal}}'],
                                capture_output=True, text=True, timeout=30)
        if result.returncode or result.stdout.strip() != 'true':
            raise ConfigurationError('The existing internal database network must be available.')


def main():
    if len(sys.argv) == 3 and sys.argv[1] == 'database-mode':
        print(database_mode(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'validate-external':
        validate_external(*(json.loads(Path(path).read_text()) for path in sys.argv[2:]))
    else:
        raise ConfigurationError('Invalid production config command.')


if __name__ == '__main__':
    try:
        main()
    except ConfigurationError as error:
        print(f"Production database configuration check failed: {error}", file=sys.stderr)
        sys.exit(2)
    except (ValueError, KeyError, TypeError, OSError, AttributeError, subprocess.SubprocessError):
        # Never include raw config, URLs, values or subprocess stderr in failures.
        print('Production database configuration check failed.', file=sys.stderr)
        sys.exit(2)
