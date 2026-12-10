# AGENTS.md

FastAPI + Celery + Vue 3 文生图 monorepo. For deep architecture, auth, gallery, and release detail read `CLAUDE.md`; this file captures only non-obvious operational facts.

## Commands

```bash
make deps       # foreground infra: postgres, redis, rustfs, migrate, worker, dispatcher (Ctrl+C to stop)
make backend    # migrate + API on :8000; rewrites DB/Redis/RustFS URLs to localhost ports
make frontend   # Vite dev server on :5173, proxies /api -> :8000
make deploy     # full containerized build + up
cd backend && uv run pytest        # all tests
cd backend && uv run pytest tests/test_reference_images.py
cd frontend && npx vue-tsc --noEmit  # typecheck
cd frontend && node --experimental-strip-types --test tests/media-state.test.mjs  # Node 22+ media policy tests
```

- Backend uses `uv` (not pip/venv). Run tests from `backend/` with `uv run pytest`.
- Backend tests use `monkeypatch`/fake objects and in-memory SQLite fixtures — no live Postgres/Redis/RustFS needed. PostgreSQL locking and Flyway migrations need separate isolated rehearsal.
- Frontend checks: `npm run test` (Node regression tests), `npm run typecheck` (application + Vite config), and `npm run build` (strict typecheck + Vite build); no lint script.
- Standalone database backups use `scripts/backup-production.sh`; read `docs/backup-and-disaster-recovery.md` before changing or running recovery commands. Shared-database production is subject to the restrictions below.

## Set up before running

- `cp .env.example .env` first — every `make` target fails if `.env` is missing.
- `backend/.env` is a **symlink to the root `.env`** (`make backend` re-creates it). Don't replace it with a real file.
- Upstream URL/key, SMTP creds live only in `.env`; never commit real values or leak to frontend.
- Keep infrastructure addresses, hostnames, usernames, SSH topology, and host fingerprints out of tracked files; repository examples use placeholders only.

## Architecture gotchas

- Backend services under `backend/app/` (api, core, db, models, services). API/worker share one Docker image (`backend/Dockerfile`).
- New migrations must also update `EXPECTED_FLYWAY_VERSION` in `backend/app/services/health.py`; the health tests check it against the latest migration filename.
- **DB schema is Flyway forward-only** migrations in `backend/db/migration/`. API startup must never run `create_all` or ad-hoc `ALTER TABLE`; schema changes go in new SQL migration files. `backend/db/init_db.py` only seeds (default user, models) — no schema.
- Never rsync a live `data/postgres` directory. Production backups use a transaction-consistent `pg_dump`; only RustFS uses rsync hard-link incrementals, and Redis is intentionally not restored.
- Job creation atomically writes job + precharge + negative credit tx + outbox event in one DB transaction; charges settle only on successful image delivery, refund fully otherwise.
- Frontend has **no state-management library** — auth is a plain Vue `reactive()` in `lib/auth.ts`. Admin and selected shared components use naive-ui; public UI styling enters through `frontend/src/style.css`, which imports semantic tokens, base rules and shell components from `frontend/src/styles/` (Tailwind CSS v4).

## Production database

- Production uses shared PostgreSQL 17. CD and off-host backup select `standalone` (default) or `external` from production `.env`; external mode requires Python 3.10+, the existing internal database network, and Compose support for `!reset` / JSON config. Never rerun old release scripts that lack this support.
- Preserve server-owned `compose.shared-postgres.yml`, `compose.sh` and `database.sh`; production maintenance uses `./compose.sh` and the database helper. Never re-enable the old `postgres` service or skip backups to bypass the current failure gate; do not start or restore into the old PG16 migration copy.
- `EASY_PAINTER_DATABASE_MODE=external` enables host-owned override/helper support. Install `scripts/backup-production.sh` and `scripts/production-config.py` together at the original off-host backup entry. Source attribution, preflight checks, backup limits and outstanding rollout criteria: [shared PostgreSQL](docs/shared-postgres.md).

## Object storage

- RustFS uses `data/rustfs`; never mount the old `data/minio` into the new service. Follow `docs/minio-to-rustfs.md` for migration and rollback.
- `MINIO_*` settings, `MinioStorageService`, and the health component key `minio` remain for compatibility; they use the MinIO S3 SDK against RustFS. Compose retains a `minio` DNS alias.
- `rustfs-permissions` prepares the new data directory for UID 10001; `storage-init` uses the backend image and must succeed before application services start.

## Versioning / release

- Root `VERSION` is canonical and holds `vX.Y.Z`; **frontend/backend manifests store the same value WITHOUT the `v` prefix** (frontend/package.json + backend/pyproject.toml).
- Bump with `python3 scripts/version.py set vX.Y.Z` so all manifests stay in sync; validate with `check`, preview release notes with `notes`.
- `CHANGELOG.md` (section format `## vX.Y.Z - YYYY-MM-DD`) is the release-notes source. Pushing a `vX.Y.Z` tag runs `version.py check` and creates the GitHub Release; don't cut a release by hand-editing manifests only.
- Every production deployment must use a newly created semantic-version tag; never deploy `main` or a bare `sha-*` build as the steady production version. Restarting the same release for recovery is not a new deployment, and rollback must pin an earlier existing version tag.
