"""Synthetic deployment data; no production credentials or infrastructure."""
import copy


def external_config():
    app = {
        'environment': {'DATABASE_URL': 'postgresql+psycopg://project:do-not-print@database.example.invalid:5432/project'},
        'networks': {'default': None, 'project-db': None},
    }
    return {
        'services': {
            **{name: copy.deepcopy(app) for name in ('api', 'worker', 'dispatcher')},
            'migrate': {
                'environment': {
                    'FLYWAY_URL': 'jdbc:postgresql://database.example.invalid:5432/project',
                    'FLYWAY_USER': 'project', 'FLYWAY_PASSWORD': 'do-not-print',
                },
                'networks': {'default': None, 'project-db': None},
            },
            'nginx': {'networks': {'default': None}},
        },
        'networks': {'default': {'name': 'test_default'},
                     'project-db': {'name': 'project-database-network', 'external': True}},
    }


# Same !reset contract as the host-owned override, with synthetic identities.
OVERRIDE = '''# Server-owned; preserve byte for byte.
services:
  postgres: !reset null
  migrate:
    depends_on: !reset {}
    environment:
      FLYWAY_URL: jdbc:postgresql://database.example.invalid:5432/${POSTGRES_DB}
    networks: [default, project-db]
  api:
    networks: [default, project-db]
  worker:
    networks: [default, project-db]
  dispatcher:
    networks: [default, project-db]
networks:
  project-db:
    external: true
    name: project-database-network
'''
