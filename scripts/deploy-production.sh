#!/usr/bin/env bash
# Run on the existing production host. Credentials remain in its .env.
set -euo pipefail
umask 077
release_tag=${1:?release tag required}
deploy_dir=${2:?deployment directory required}
bundle_dir=$(cd -- "$(dirname -- "$0")/.." && pwd)
[[ "$release_tag" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || exit 2
cd -- "$deploy_dir"
deploy_dir=$(pwd -P)
test -f .env && test -f compose.yml
command -v flock >/dev/null
command -v python3 >/dev/null
exec 9>.deploy.lock
flock -w 1800 9
previous_tag=$(sed -n 's/^IMAGE_TAG=//p' .env)
[[ "$previous_tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Existing deployment must pin a release tag.' >&2; exit 2; }
# Reject stale releases even when builds finish out of order.
if [[ "$release_tag" != "$previous_tag" && "$(printf '%s\n' "$previous_tag" "$release_tag" | sort -V | tail -n 1)" != "$release_tag" ]]; then
  echo 'Skipping an older release.'
  exit 0
fi
database_mode=$(python3 "$bundle_dir/scripts/production-config.py" database-mode .env)
compose=(docker compose --project-directory "$deploy_dir" --env-file "$deploy_dir/.env" -f "$deploy_dir/compose.yml")
candidate=(docker compose --project-directory "$deploy_dir" --env-file "$deploy_dir/.env" -f "$bundle_dir/deploy/compose.yml")
if [[ "$database_mode" == external ]]; then
  test -r compose.shared-postgres.yml
  test -x database.sh
  test -x compose.sh
  compose+=(-f "$deploy_dir/compose.shared-postgres.yml")
  candidate+=(-f "$deploy_dir/compose.shared-postgres.yml")
fi
changed=false
snapshot='not created'
preflight_dir=$(mktemp -d "$deploy_dir/.deploy-preflight.XXXXXXXX")
finish() {
  result=$?
  rm -rf -- "$preflight_dir"
  if (( result != 0 )); then
    if [[ "$changed" == true ]]; then
      echo "Deployment failed. Recovery files: $snapshot; previous release: $previous_tag. No automatic schema rollback." >&2
    else
      echo 'Preflight failed; production configuration was not changed.' >&2
    fi
  fi
}
trap finish EXIT
cp -p .env compose.yml "$preflight_dir/"
if [[ "$database_mode" == external ]]; then
  cp -p compose.shared-postgres.yml compose.sh database.sh "$preflight_dir/"
  "${compose[@]}" config --format json > "$preflight_dir/current.json"
  IMAGE_TAG="$release_tag" "${candidate[@]}" config --format json > "$preflight_dir/candidate.json"
  python3 "$bundle_dir/scripts/production-config.py" validate-external "$preflight_dir/current.json" "$preflight_dir/candidate.json"
  ./database.sh ready >/dev/null
else
  IMAGE_TAG="$release_tag" "${candidate[@]}" config --quiet
fi
IMAGE_TAG="$release_tag" "${candidate[@]}" pull
if [[ "$database_mode" == external ]]; then
  # Read-only connectivity check with the actual project credentials/network.
  # The host helper may have maintenance privileges; it cannot prove this path.
  if ! IMAGE_TAG="$release_tag" "${candidate[@]}" run --rm --no-deps migrate -connectRetries=0 info > "$preflight_dir/flyway-info.log" 2>&1; then
    echo 'External database connection preflight failed.' >&2
    exit 1
  fi
fi
snapshot="backups/deploy-$(date -u +%Y%m%dT%H%M%SZ)-$release_tag"
mkdir -p "$snapshot"
cp -p .env "$snapshot/env"
cp -p compose.yml "$snapshot/compose.yml"
if [[ "$database_mode" == external ]]; then
  cp -p compose.shared-postgres.yml compose.sh database.sh "$snapshot/"
fi
chmod 600 "$snapshot/"*
printf '%s\n' "$database_mode" > "$snapshot/database-mode"
# Preflight and backup happen before any service stops or schema changes.
if [[ "$database_mode" == external ]]; then
  ./database.sh dump > "$snapshot/database.dump"
  test -s "$snapshot/database.dump"
  ./database.sh verify < "$snapshot/database.dump"
else
  "${compose[@]}" exec -T postgres sh -c 'pg_dump --format=custom --serializable-deferrable -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$snapshot/database.dump"
  test -s "$snapshot/database.dump"
  "${compose[@]}" exec -T postgres pg_restore --file=/dev/null < "$snapshot/database.dump"
fi
sha256sum "$snapshot/database.dump" > "$snapshot/database.dump.sha256"
echo "Saved deployment recovery point: $snapshot"
for config_file in .env compose.yml; do
  cmp -s "$preflight_dir/$config_file" "$config_file" || { echo 'Production configuration changed during preflight.' >&2; exit 1; }
done
if [[ "$database_mode" == external ]]; then
  for config_file in compose.shared-postgres.yml compose.sh database.sh; do
    cmp -s "$preflight_dir/$config_file" "$config_file" || { echo 'Server database configuration changed during preflight.' >&2; exit 1; }
  done
fi
# Gracefully drain the worker before running forward-only migrations.
changed=true
"${compose[@]}" stop -t 30 nginx api dispatcher
"${compose[@]}" stop -t 750 worker
cp "$bundle_dir/deploy/compose.yml" compose.yml
# Persist only IMAGE_TAG; never source or print the production environment.
sed "s/^IMAGE_TAG=.*/IMAGE_TAG=$release_tag/" .env > .env.deploy-tmp
mv .env.deploy-tmp .env
export IMAGE_TAG="$release_tag"
"${compose[@]}" run --rm migrate
"${compose[@]}" up -d --wait --wait-timeout 180
for attempt in $(seq 1 30); do
  if "${compose[@]}" exec -T api python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/api/v1/health/ready", timeout=5)' >/dev/null 2>&1; then
    "${compose[@]}" exec -T worker celery -A app.worker.celery_app inspect ping --timeout 10 >/dev/null
    "${compose[@]}" exec -T nginx wget -q -O /dev/null http://127.0.0.1/api/v1/health/ready
    echo "Production ready: $release_tag"
    exit 0
  fi
  sleep 5
done
echo 'Readiness check timed out.' >&2
exit 1
