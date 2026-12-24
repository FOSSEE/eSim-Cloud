#!/usr/bin/env bash
#
# One command that checks the simulation and infrastructure work still holds.
#
#   ./e2e/run.sh                 start a private stack, test it, stop it
#   ./e2e/run.sh --keep          same, but leave it up: the next run is quick
#   ./e2e/run.sh --url URL       test a stack that is already running
#   ./e2e/run.sh --grep PATTERN  only tests whose title matches
#   ./e2e/run.sh --slow          add tests that wait for a time limit
#   ./e2e/run.sh --chaos         add tests that kill the worker and freeze Redis
#   ./e2e/run.sh --all           everything
#   ./e2e/run.sh --down          stop the private stack, then exit
#
# Options:
#   --port N   first of four free host ports for the private stack (8390)
#
# The private stack is the compose project "esim-e2e" with its own database,
# so your own containers and data are never touched. Its volumes are kept
# between runs. Exit code: 0 when everything passed.
#
# Needs podman (or E2E_ENGINE=docker), the matching compose, curl and Node 18+.

set -Eeuo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
PROJECT=esim-e2e
ENGINE="${E2E_ENGINE:-podman}"
PORT=8390 URL="" GREP="" KEEP=0 DOWN=0 SLOW="" CHAOS="" STARTED=0

say()  { printf '\n==> %s\n' "$*"; }
die()  { printf '\nerror: %s\n' "$*" >&2; exit 2; }
usage() { sed -n '3,/^$/p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --url|--grep|--port)
      [[ $# -gt 1 ]] || die "$1 needs a value"
      case "$1" in --url) URL="${2%/}" ;; --grep) GREP="$2" ;; --port) PORT="$2" ;; esac
      shift ;;
    --keep)  KEEP=1 ;;
    --slow)  SLOW=1 ;;
    --chaos) CHAOS=1 ;;
    --all)   SLOW=1; CHAOS=1 ;;
    --down)  DOWN=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; die "unknown option $1" ;;
  esac
  shift
done
[[ "$PORT" =~ ^[0-9]{4,5}$ ]] || die "--port must be between 1024 and 65532"

if [[ "$ENGINE" == docker ]]; then COMPOSE=(docker compose)
else COMPOSE=("$(command -v podman-compose || echo "$HOME/.local/bin/podman-compose")"); fi

dc() {
  (cd "$ROOT" && ESIM_HTTP_PORT=$PORT ESIM_DJANGO_PORT=$((PORT + 1)) \
    ESIM_EDA_PORT=$((PORT + 2)) ESIM_ARDUINO_PORT=$((PORT + 3)) \
    EDA_PUBLIC_URL="http://localhost:$PORT/eda" ESIM_DEV_TAG=e2e-suite \
    timeout "${DC_LIMIT:-3600}" "${COMPOSE[@]}" -p "$PROJECT" -f docker-compose.dev.yml \
    -f e2e/compose.override.yml --env-file .env "$@")
}

# An unknown job is a 404 that Django can only give after asking the database.
api_up() {
  [[ "$(curl -s -o /dev/null -m 5 -w '%{http_code}' \
    "$1/api/simulation/status/00000000-0000-0000-0000-000000000000")" == 404 ]]
}
eda_up() { curl -fs -o /dev/null -m 10 "$1/eda/"; }

wait_for() { # description, seconds, command...
  local what="$1" limit="$2" start=$SECONDS; shift 2
  until "$@" >/dev/null 2>&1; do
    (( SECONDS - start < limit )) || return 1
    sleep 1
  done
  echo "    $what ready after $((SECONDS - start)) s"
}

show_logs() {
  "$ENGINE" logs --tail 40 "${PROJECT}_$1_1" 2>&1 | cut -c1-300 >&2 || true
}

manage() { dc run --rm --no-deps -T django python -W ignore manage.py "$@"; }

start_stack() {
  [[ -f "$ROOT/.env" ]] || die "no .env yet. Run ./setup-dev.sh once, or copy .env.example and fill it in."
  STARTED=1
  # Same preparation as setup-dev.sh
  mkdir -p "$ROOT/esim-cloud-backend/file_storage"
  cp -rn "$ROOT/esim-cloud-backend/workflowAPI/fixtures/circuit_images_esim" \
    "$ROOT/esim-cloud-backend/file_storage/" 2>/dev/null || true

  say "Building images (cached after the first time)"
  dc build > "$HERE/build.log" 2>&1 || { tail -40 "$HERE/build.log" >&2; die "build failed, see e2e/build.log"; }

  say "Starting the stack on http://localhost:$PORT"
  # All at once, as a developer would: Django has to wait for the database
  # podman-compose waits forever for a container that failed to start
  DC_LIMIT=600 dc up -d > "$HERE/up.log" 2>&1 || { tail -20 "$HERE/up.log" >&2; show_logs db; die "could not start the stack"; }
  manage migrate --noinput > "$HERE/up.log" 2>&1 || { tail -40 "$HERE/up.log" >&2; die "migrations failed"; }
}

wait_healthy() {
  wait_for backend 120 api_up "$URL" || { [[ -z "$OWN" ]] || show_logs django; die "the API does not answer at $URL/api"; }
  # The first start installs node_modules, which can take minutes
  wait_for frontend 1200 eda_up "$URL" || { [[ -z "$OWN" ]] || show_logs eda-frontend; die "the frontend does not answer at $URL/eda/"; }
}

stop_stack() { dc down > "$HERE/up.log" 2>&1 || { cat "$HERE/up.log" >&2; return 1; }; }

cleanup() {
  local code=$?
  if (( STARTED && ! KEEP )); then
    say "Stopping the stack (its volumes are kept)"
    stop_stack || true
  elif (( STARTED )); then
    echo; echo "The stack is still up at $URL. Stop it with: e2e/run.sh --down"
  fi
  exit "$code"
}

if (( DOWN )); then stop_stack; echo "Stopped $PROJECT."; exit 0; fi
trap cleanup EXIT

OWN=1
if [[ -n "$URL" && "$URL" != "http://localhost:$PORT" ]]; then OWN=""; fi
URL="${URL:-http://localhost:$PORT}"

if [[ -z "$OWN" ]]; then
  say "Testing the running stack at $URL"
  [[ -z "$CHAOS" ]] || die "--chaos kills containers, so it only runs on the private stack"
  # Reading the sign-up code needs the containers; find them by their port
  HTTP="${URL##*:}"; [[ "$HTTP" =~ ^[0-9]+$ ]] || HTTP=80
  PROJECT="$("$ENGINE" ps --format '{{.Names}} {{.Ports}}' 2>/dev/null \
    | sed -nE "s/^([^ ]+)[_-]nginx[_-]1 .*:$HTTP->80.*/\1/p" | head -n1 || true)"
  [[ -n "$PROJECT" ]] && echo "    containers: ${PROJECT}_*" \
    || echo "    no local containers found: tests that need them will be skipped"
elif api_up "$URL" && eda_up "$URL"; then
  say "Reusing the stack at $URL"
  # Django and the frontend reload edited code by themselves, Celery does not
  "$ENGINE" restart "${PROJECT}_celery_1" "${PROJECT}_celery-beat_1" >/dev/null
  echo "    restarted the workers to load the current code"
  "$ENGINE" exec "${PROJECT}_django_1" python -W ignore manage.py migrate --noinput >/dev/null
else
  start_stack
fi
wait_healthy

if [[ -n "$PROJECT" ]]; then
  # Fixed gallery circuits only reach an existing database when reloaded
  "$ENGINE" exec "${PROJECT}_django_1" python -W ignore manage.py \
    loaddata gallery_setup | sed 's/^/    gallery: /'
fi

cd "$HERE"
if [[ ! -d node_modules/@playwright/test || package-lock.json -nt node_modules ]]; then
  say "Installing Playwright"
  npm ci --no-audit --no-fund
fi
npx playwright install chromium >/dev/null || die "could not install the test browser"

say "Running the tests"
rm -f test-results/results.json
code=0
E2E_URL="$URL" E2E_PROJECT="$PROJECT" E2E_ENGINE="$ENGINE" \
  E2E_SLOW="$SLOW" E2E_CHAOS="$CHAOS" \
  npx playwright test ${GREP:+--grep "$GREP"} || code=$?

node helpers/summary.js || true
exit "$code"
