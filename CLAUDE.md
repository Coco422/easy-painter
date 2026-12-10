# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Easy Painter is a text-to-image generation app with user authentication. Users submit prompts via the frontend; the backend atomically creates the job, billing reservation, credit transaction, and transactional outbox event. A dispatcher publishes the Celery task, the worker calls a private upstream image API and stores the result in RustFS, and the frontend polls for completion.

## Tech Stack

- **Frontend**: Vue 3 + Vite + TypeScript + vue-router + Tailwind CSS v4
- **Backend**: FastAPI + SQLAlchemy + Celery + Redis + PostgreSQL + RustFS
- **Auth**: JWT (bcrypt password hashing, PyJWT tokens)
- **Python tooling**: `uv` (dependency management), `pytest` (testing)
- **Infra**: Docker Compose (Flyway migrate, nginx, api, dispatcher, worker, redis, postgres, rustfs, storage-init)

## Common Commands

```bash
# Start infrastructure (postgres, redis, rustfs, worker) — runs in foreground, Ctrl+C to stop
make deps

# Start backend API server (auto-reload on port 8000)
make backend

# Start frontend dev server (port 5173, proxies /api → localhost:8000)
make frontend

# Local container deployment (production uses formal-tag CD)
make deploy

# Run backend tests
cd backend && uv run pytest

# Run a single test file
cd backend && uv run pytest tests/test_reference_images.py

# Type-check frontend
cd frontend && npx vue-tsc --noEmit

# Synchronize and validate a semantic version
python3 scripts/version.py set vX.Y.Z
python3 scripts/version.py check vX.Y.Z

# Preview the GitHub Release body sourced from CHANGELOG.md
python3 scripts/version.py notes vX.Y.Z

# Validate the production backup script
bash -n scripts/backup-production.sh
```

Infrastructure identities and access topology must remain outside the repository.

## Detailed References

- [Architecture and module map](docs/architecture.md): request flow, auth, billing, creation, MCP, canvas, artwork lifecycle and source entry points. Read the relevant section before changing these areas.
- [Setup and operations](docs/setup-and-operations.md)
- [Production CD](docs/continuous-deployment.md)
- [Shared PostgreSQL maintenance boundaries and rollout checks](docs/shared-postgres.md)
- [Backup and disaster recovery](docs/backup-and-disaster-recovery.md)

## Key Design Decisions

- Production uses shared PostgreSQL 17; CD/off-host backup read `EASY_PAINTER_DATABASE_MODE` from production `.env` (default `standalone`, shared `external`). External preflight requires Python 3.10+, Compose `!reset`/JSON config and the existing internal project database network. Never rerun old release scripts without this support. Preserve server-owned Compose overrides/helpers, use `./compose.sh` for maintenance, and never start or restore into the old PG16 migration copy.
- Upstream API credentials never reach the frontend — only stored in `.env` and backend container env vars
- Model capabilities live in `model_configs` and are editable in admin; `PUBLIC_MODELS_JSON` is only a seed/fallback. Per-model `max_reference_images` defaults to 5 and is independent of the user-group reference library quota.
- Staged reference uploads deduplicate byte-identical content within the same account using existing `media_hash` (SHA-256). Reuse only live available images before quota/eviction checks; preserve filename, creation time and expiry. New uploads store hashes immediately; matching-size legacy candidates without hashes are read and backfilled under the user/source row locks. Failed legacy reads abort without uploading or evicting. No schema migration is needed.
- Jobs accept ordered `reference_image_ids`, preserve legacy single-image inputs, and snapshot private copies in `generation_jobs.reference_images` (V8). Worker reads snapshots with a legacy-column fallback; cleanup must cover all copies. GPT Image uses repeated `image` multipart fields, while multi-image Seedream uses `image[]`.
- The `api` and `worker` services share the same Docker image (`backend/Dockerfile`)
- Dev mode (`make backend`) rewrites DB/Redis/RustFS connection strings to use localhost ports
- `backend/.env` is a symlink to the project root `.env`
- Admin uses a separate JWT (not a user account) — verified via `ADMIN_SECRET_KEY` env var
- No frontend state management library — auth state is a simple Vue `reactive()` object in `lib/auth.ts`
- Frontend and backend must be released together; the version center only reports updates and does not perform partial upgrades
- `.github/workflows/ci.yml` runs backend pytest, frontend Node tests, explicit app/Vite typechecks and build, and release/deployment checks on PRs to main. Container builds reuse it; formal tags require CI, all three images, and the reusable Release job to succeed before production CD. Configuration and failure recovery: `docs/continuous-deployment.md`. It deploys only tags whose commits are on main, using production environment SSH Secrets.
- Every production deployment pins a newly created `vX.Y.Z` tag; `main` and `sha-*` images are build/diagnostic artifacts, not steady production releases
- Database schema is managed only by forward-only Flyway SQL migrations; API startup must not run `create_all` or ad-hoc `ALTER TABLE`
