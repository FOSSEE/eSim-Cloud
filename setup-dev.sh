#!/usr/bin/env bash
#
# setup-dev.sh: one-shot local setup for eSim-Cloud.
#
# From a fresh clone this script:
#   1. creates .env from .env.example if missing (random local secrets)
#   2. checks prerequisites (Docker or Podman, Compose, disk, RAM, free ports)
#   3. builds all containers
#   4. starts Postgres + Redis and waits until Postgres is ready
#   5. applies migrations, collects static files
#   6. seeds the database once (admin user, KiCad symbol libraries, gallery)
#   7. starts the whole stack and waits until it answers
#   8. optionally runs the backend and frontend test suites
#
# It is idempotent: re-running it skips what is already done.
#
# Usage:
#   ./setup-dev.sh             set up (if needed) and start everything
#   ./setup-dev.sh --test      same, then run backend + frontend tests
#   ./setup-dev.sh --test-only run tests against an already running stack
#   ./setup-dev.sh --status    show container status and URLs
#   ./setup-dev.sh --logs [service]
#   ./setup-dev.sh --down      stop the stack and make sure its port is free
#   ./setup-dev.sh --reset     DELETE local DB/Redis data and set up from scratch
#
# Options:
#   --port N   serve the app on http://localhost:N instead of port 80
#              (also usable with --down/--status; remembered while running)
#   --fresh    refresh caches: rebuild images without Docker cache, pull base
#              images, clear frontend build caches, re-collect static files,
#              recreate containers (database data is kept)
#   --yes      do not ask for confirmation (for --reset and freeing a port)
#   --force    continue even if the disk/RAM checks fail
#   -h|--help  show this help
#
# Examples:
#   ./setup-dev.sh --port 8080 --fresh   start on :8080 with all caches refreshed
#   ./setup-dev.sh --down --port 8080    stop it and free port 8080

set -Eeuo pipefail

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="docker-compose.dev.yml"
ENV_FILE=".env"
MIN_DISK_GB=15          # images + node_modules for two frontends
MIN_RAM_GB=4
HTTP_PORT=""            # set by --port, else reused from the running stack, else 80
SIDE_PORTS=()
ADMIN_USER="admin"
ADMIN_PASS="admin"      # dev-only default, same as esim-cloud-backend/migrations.sh
DB_WAIT_SECS=180
BACKEND_WAIT_SECS=300
FRONTEND_WAIT_SECS=1200 # first `npm install` inside the containers is slow

cd "$ROOT_DIR"

# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
if [[ -t 1 ]]; then
  C_RED=$'\033[31m'; C_GRN=$'\033[32m'; C_YLW=$'\033[33m'; C_BLU=$'\033[34m'; C_OFF=$'\033[0m'
else
  C_RED=""; C_GRN=""; C_YLW=""; C_BLU=""; C_OFF=""
fi
step() { printf '\n%s==> %s%s\n' "$C_BLU" "$*" "$C_OFF"; }
ok()   { printf '%s  ✓ %s%s\n' "$C_GRN" "$*" "$C_OFF"; }
warn() { printf '%s  ! %s%s\n' "$C_YLW" "$*" "$C_OFF" >&2; }
die()  { printf '%s  ✗ %s%s\n' "$C_RED" "$*" "$C_OFF" >&2; exit 1; }

trap 'die "Failed at line $LINENO: $BASH_COMMAND"' ERR

usage() { sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; }

# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------
ACTION="up"
RUN_TESTS=0
ASSUME_YES=0
FORCE=0
FRESH=0
LOG_SERVICE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --test)      RUN_TESTS=1 ;;
    --test-only) ACTION="test" ;;
    --status)    ACTION="status" ;;
    --logs)      ACTION="logs"; if [[ $# -gt 1 && "$2" != --* ]]; then LOG_SERVICE="$2"; shift; fi ;;
    --down)      ACTION="down" ;;
    --reset)     ACTION="reset" ;;
    --yes|-y)    ASSUME_YES=1 ;;
    --force)     FORCE=1 ;;
    --fresh)     FRESH=1 ;;
    --port)      [[ $# -gt 1 ]] || die "--port needs a number"; HTTP_PORT="$2"; shift ;;
    --port=*)    HTTP_PORT="${1#*=}" ;;
    -h|--help)   usage; exit 0 ;;
    *)           usage; die "Unknown option: $1" ;;
  esac
  shift
done

# ---------------------------------------------------------------------------
# Container engine: Docker, or rootless Podman when Docker is not installed.
# With Podman, every `docker ...` call below runs `podman ...` instead.
# ---------------------------------------------------------------------------
select_engine() {
  ENGINE=docker
  if [[ "$(env_default ESIM_ENGINE auto)" == podman ]] || ! command -v docker >/dev/null 2>&1; then
    command -v podman >/dev/null 2>&1 || die "Install Docker or Podman first."
    ENGINE=podman
    docker() { podman "$@"; }
  fi
}

# ---------------------------------------------------------------------------
# Compose detection
# ---------------------------------------------------------------------------
COMPOSE=()
detect_compose() {
  if [[ "$ENGINE" == podman ]]; then
    command -v podman-compose >/dev/null 2>&1 \
      || die "podman-compose not found. Install it: pip install --user podman-compose"
    COMPOSE=(podman-compose)
  elif docker compose version >/dev/null 2>&1; then
    COMPOSE=(docker compose)
  elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=(docker-compose)
  else
    die "Docker Compose not found. Install the Compose plugin: https://docs.docker.com/compose/install/"
  fi
  COMPOSE_NAME="${COMPOSE[*]}"
  COMPOSE+=(-f "$COMPOSE_FILE" --env-file "$ENV_FILE")
  PROJECT_NAME="$(env_default COMPOSE_PROJECT_NAME "")"
  if [[ -n "$PROJECT_NAME" ]]; then
    COMPOSE+=(-p "$PROJECT_NAME")
  else
    PROJECT_NAME="$(basename "$ROOT_DIR" | tr '[:upper:]' '[:lower:]')"
  fi
}
dc() { "${COMPOSE[@]}" "$@"; }

# Container id of a compose service (podman-compose's `ps` takes no service name).
service_id() {
  if [[ "$ENGINE" == podman ]]; then
    docker ps -aq --filter "label=com.docker.compose.project=$PROJECT_NAME" \
      --filter "label=com.docker.compose.service=$1" 2>/dev/null | head -n1
  else
    dc ps -q "$1" 2>/dev/null | head -n1
  fi
}

# True if the service's container is running (works with Compose v1 and v2).
is_running() {
  local id
  id="$(service_id "$1")"
  [[ -n "$id" ]] && [[ "$(docker inspect -f '{{.State.Running}}' "$id" 2>/dev/null)" == "true" ]]
}

# Read a key from .env (last occurrence wins, quotes stripped).
env_get() {
  local key="$1"
  [[ -f "$ENV_FILE" ]] || return 0
  { grep -E "^[[:space:]]*${key}=" "$ENV_FILE" || true; } | tail -n1 | cut -d= -f2- | sed -e 's/^["'\'']//' -e 's/["'\'']$//' -e 's/[[:space:]]*$//'
}

# Shell overrides take precedence over the file, including for older .env files
# that predate the optional port and engine settings.
env_default() {
  local value="${!1:-$(env_get "$1")}"
  printf '%s' "${value:-$2}"
}

# Host port nginx is currently published on (empty if not running).
running_http_port() {
  local id
  id="$(service_id nginx)"
  [[ -n "$id" ]] || return 0
  [[ "$(docker inspect -f '{{.State.Running}}' "$id" 2>/dev/null)" == "true" ]] || return 0
  docker port "$id" 80/tcp 2>/dev/null | head -n1 | sed 's/.*://'
}

# Decide the HTTP port and export the variables compose substitutes.
resolve_port() {
  local p used=""
  ESIM_EDA_PORT="$(env_default ESIM_EDA_PORT 3000)"
  ESIM_ARDUINO_PORT="$(env_default ESIM_ARDUINO_PORT 4200)"
  ESIM_DJANGO_PORT="$(env_default ESIM_DJANGO_PORT 8000)"
  export ESIM_EDA_PORT ESIM_ARDUINO_PORT ESIM_DJANGO_PORT
  SIDE_PORTS=("$ESIM_EDA_PORT" "$ESIM_ARDUINO_PORT" "$ESIM_DJANGO_PORT")
  if [[ -z "$HTTP_PORT" ]]; then
    HTTP_PORT="$(running_http_port)"
    HTTP_PORT="${HTTP_PORT:-$(env_default ESIM_HTTP_PORT 80)}"
  fi
  for p in "$HTTP_PORT" "${SIDE_PORTS[@]}"; do
    [[ "$p" =~ ^[1-9][0-9]{0,4}$ ]] && (( p <= 65535 )) || die "Invalid host port"
    [[ " $used " != *" $p "* ]] || die "Duplicate host port $p"
    used+=" $p"
  done
  if (( HTTP_PORT < 1024 )) && [[ "$HTTP_PORT" != 80 && "$ENGINE" == docker ]]; then
    warn "Port $HTTP_PORT is privileged; rootless Docker may refuse it"
  fi
  if [[ "$HTTP_PORT" == 80 ]]; then BASE_URL="http://localhost"; else BASE_URL="http://localhost:${HTTP_PORT}"; fi
  # Shell variables take precedence over --env-file for compose substitution.
  export ESIM_HTTP_PORT="$HTTP_PORT"
  export EDA_PUBLIC_URL="${BASE_URL}/eda"
}

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# Rootless Podman cannot publish ports below net.ipv4.ip_unprivileged_port_start
# (1024 by default), so nginx on port 80 would never start. Lower the limit to
# the HTTP port and persist it, so sudo is needed only on the first run.
SYSCTL_PORT_KEY="net.ipv4.ip_unprivileged_port_start"
SYSCTL_PORT_CONF="/etc/sysctl.d/99-esim-cloud.conf"
allow_low_port() {
  local p="$1" start
  [[ "$ENGINE" == podman && $EUID -ne 0 ]] || return 0
  start="$(sysctl -n "$SYSCTL_PORT_KEY" 2>/dev/null || echo 1024)"
  (( p >= start )) && return 0
  warn "Rootless Podman cannot publish port $p ($SYSCTL_PORT_KEY=$start); lowering it to $p (needs sudo)"
  if ! sudo -n true 2>/dev/null && [[ ! -t 0 ]]; then
    die "sudo needs a password but there is no terminal. Run once in a terminal:
       sudo sysctl -w $SYSCTL_PORT_KEY=$p && echo $SYSCTL_PORT_KEY=$p | sudo tee $SYSCTL_PORT_CONF
     or use an unprivileged port: --port 8080"
  fi
  sudo sysctl -w "$SYSCTL_PORT_KEY=$p" >/dev/null
  echo "$SYSCTL_PORT_KEY=$p" | sudo tee "$SYSCTL_PORT_CONF" >/dev/null
  ok "Port $p allowed for rootless containers (saved in $SYSCTL_PORT_CONF)"
}

# Container publishing a host port, if any (Podman has no publish= filter).
container_on_port() {
  if [[ "$ENGINE" == podman ]]; then
    docker ps --format '{{.ID}} {{.Ports}}' | grep -E "[:]$1->" | awk '{print $1}' | head -n1
  else
    docker ps -q --filter "publish=$1" | head -n1
  fi
}

# Report (and optionally stop) whatever still listens on a port.
free_port() {
  local p="$1" cid pid cmd answer
  port_busy "$p" || { ok "Port $p is free"; return 0; }

  cid="$(container_on_port "$p")"
  if [[ -n "$cid" ]]; then
    warn "Port $p is held by container $(docker inspect -f '{{.Name}}' "$cid" | sed 's#^/##') ($cid)"
    if (( ! ASSUME_YES )); then
      read -r -p "  Stop that container? [y/N] " answer
      [[ "$answer" =~ ^[Yy]$ ]] || die "Port $p left in use."
    fi
    docker stop "$cid" >/dev/null
    ok "Stopped container $cid; port $p is free"
    return 0
  fi

  pid=""
  if command -v lsof >/dev/null 2>&1; then
    pid="$(lsof -t -iTCP:"$p" -sTCP:LISTEN 2>/dev/null | head -n1 || true)"
  elif command -v ss >/dev/null 2>&1; then
    pid="$(ss -ltnpH "sport = :$p" 2>/dev/null | grep -o 'pid=[0-9]*' | head -n1 | cut -d= -f2 || true)"
  fi
  if [[ -z "$pid" ]]; then
    die "Port $p is in use by a process this user cannot see (likely root). Check: sudo ss -ltnp 'sport = :$p'"
  fi
  cmd="$(ps -o args= -p "$pid" 2>/dev/null | cut -c1-80)"
  warn "Port $p is held by PID $pid: $cmd"
  if (( ! ASSUME_YES )); then
    read -r -p "  Terminate PID $pid? [y/N] " answer
    [[ "$answer" =~ ^[Yy]$ ]] || die "Port $p left in use."
  fi
  kill "$pid" 2>/dev/null || die "Could not signal PID $pid (try: sudo kill $pid)"
  for _ in 1 2 3 4 5; do port_busy "$p" || break; sleep 1; done
  port_busy "$p" && die "PID $pid still holds port $p (try: kill -9 $pid)"
  ok "Port $p is free"
}

# ---------------------------------------------------------------------------
# 2. Prerequisites
# ---------------------------------------------------------------------------
check_prereqs() {
  step "Checking prerequisites"

  [[ -f "$COMPOSE_FILE" ]] || die "$COMPOSE_FILE not found. Run this from the repo root."
  command -v git >/dev/null    || die "git is not installed."
  command -v docker >/dev/null || die "Docker (or Podman) is not installed: https://docs.docker.com/engine/install/"
  command -v curl >/dev/null   || die "curl is not installed."

  if [[ "$ENGINE" == podman ]]; then
    docker info >/dev/null 2>&1 || die "Podman is not working. Check: podman info"
    ok "Podman $(docker version --format '{{.Client.Version}}' 2>/dev/null)"
  else
    if ! docker info >/dev/null 2>&1; then
      if [[ "$(uname -s)" == "Linux" ]] && ! groups | grep -qw docker && [[ $EUID -ne 0 ]]; then
        die "Cannot talk to the Docker daemon. Add yourself to the docker group:
       sudo usermod -aG docker \$USER && newgrp docker
     or start the daemon: sudo systemctl start docker"
      fi
      die "Docker daemon is not running. Start Docker and re-run."
    fi
    ok "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null)"
  fi

  detect_compose
  ok "Compose: $COMPOSE_NAME"
  resolve_port
  allow_low_port "$HTTP_PORT"

  # Disk space where images are stored (fall back to repo dir).
  local docker_root avail_kb avail_gb root_fmt='{{.DockerRootDir}}'
  [[ "$ENGINE" == podman ]] && root_fmt='{{.Store.GraphRoot}}'
  docker_root="$(docker info --format "$root_fmt" 2>/dev/null || true)"
  [[ -d "$docker_root" ]] || docker_root="$ROOT_DIR"
  avail_kb="$(df -Pk "$docker_root" 2>/dev/null | awk 'NR==2{print $4}')"
  avail_gb=$(( ${avail_kb:-0} / 1024 / 1024 ))
  if (( avail_gb < MIN_DISK_GB )); then
    if (( FORCE )); then
      warn "Only ${avail_gb} GB free at $docker_root (need ~${MIN_DISK_GB} GB); continuing because of --force"
    else
      die "Only ${avail_gb} GB free at $docker_root; the build needs ~${MIN_DISK_GB} GB.
     Free space (e.g. 'docker system prune') or re-run with --force."
    fi
  else
    ok "Disk: ${avail_gb} GB free"
  fi

  # RAM (Linux only; macOS/WSL users rely on Docker Desktop settings).
  if [[ -r /proc/meminfo ]]; then
    local mem_gb
    mem_gb=$(( $(awk '/MemTotal/{print $2}' /proc/meminfo) / 1024 / 1024 ))
    if (( mem_gb < MIN_RAM_GB )); then
      warn "Only ${mem_gb} GB RAM; frontend builds may be killed (need ~${MIN_RAM_GB} GB)"
    else
      ok "RAM: ${mem_gb} GB"
    fi
  fi

  # Ports, ignoring ones already held by this project's containers.
  local ours busy=() ports=("$HTTP_PORT" "${SIDE_PORTS[@]}") old_http
  ours="$(dc ps --format '{{.Ports}}' 2>/dev/null || true)"
  old_http="$(running_http_port)"
  for p in "${ports[@]}"; do
    if grep -qE "(0\.0\.0\.0|127\.0\.0\.1|\[::\]|:::?):${p}->" <<<"$ours"; then continue; fi
    if port_busy "$p"; then busy+=("$p"); fi
  done
  if (( ${#busy[@]} )); then
    die "Port(s) ${busy[*]} already in use. Choose free ESIM_*_PORT values or use --port for HTTP."
  fi
  if [[ -n "$old_http" && "$old_http" != "$HTTP_PORT" ]]; then
    ok "Moving the app from port $old_http to $HTTP_PORT"
  fi
  ok "Ports ${ports[*]} are free"

  # SELinux: compose mounts already use :z, just inform.
  if command -v getenforce >/dev/null 2>&1 && [[ "$(getenforce)" == "Enforcing" ]]; then
    ok "SELinux enforcing (volume mounts are relabelled with :z)"
  fi
}

# ---------------------------------------------------------------------------
# 1. .env
# ---------------------------------------------------------------------------
# Read a fixed amount so pipefail cannot turn a short read into SIGPIPE.
rand() { od -v -An -N "${1:-24}" -tx1 /dev/urandom | tr -d '[:space:]'; }

ensure_env() {
  step "Checking $ENV_FILE"
  if [[ ! -f "$ENV_FILE" ]]; then
    [[ -r .env.example ]] || die "Missing or unreadable .env.example"
    local db_pass secret root_pass
    db_pass="$(rand)"
    secret="$(rand 32)"
    root_pass="$(rand)"
    # noclobber also protects a file created concurrently by another run.
    (
      umask 077
      set -C
      sed -e "s/^SECRET_KEY=.*/SECRET_KEY=$secret/" \
          -e "s/^SQL_PASSWORD=.*/SQL_PASSWORD=$db_pass/" \
          -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$db_pass/" \
          -e "s/^MYSQL_PASSWORD=.*/MYSQL_PASSWORD=$db_pass/" \
          -e "s/^MYSQL_ROOT_PASSWORD=.*/MYSQL_ROOT_PASSWORD=$root_pass/" \
          .env.example > "$ENV_FILE"
    )
    ok "Created $ENV_FILE from .env.example with random local secrets"
  else
    ok "$ENV_FILE exists, keeping it"
  fi

  local k missing=()
  for k in SQL_ENGINE SQL_HOST SQL_DATABASE SQL_USER SQL_PASSWORD POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD TAG_REDIS EDA_PUBLIC_URL; do
    [[ -n "$(env_get "$k")" ]] || missing+=("$k")
  done
  (( ${#missing[@]} == 0 )) || die "$ENV_FILE is missing: ${missing[*]}. See .env.example for the required settings."

  if [[ "$(env_get SQL_USER)" != "$(env_get POSTGRES_USER)" || "$(env_get SQL_PASSWORD)" != "$(env_get POSTGRES_PASSWORD)" ]]; then
    warn "SQL_USER/SQL_PASSWORD differ from POSTGRES_USER/POSTGRES_PASSWORD; Django may fail to connect"
  fi
}

# ---------------------------------------------------------------------------
# 3. Directories and static assets
# ---------------------------------------------------------------------------
prepare_dirs() {
  step "Preparing local directories"
  mkdir -p esim-cloud-backend/file_storage postgres_data redis_data
  if [[ -d esim-cloud-backend/workflowAPI/fixtures/circuit_images_esim ]]; then
    cp -rn esim-cloud-backend/workflowAPI/fixtures/circuit_images_esim esim-cloud-backend/file_storage/ 2>/dev/null || true
    ok "Gallery images copied to file_storage"
  fi
}

# ---------------------------------------------------------------------------
# 4. Build
# ---------------------------------------------------------------------------
build_images() {
  DOCKER_CLIENT_TIMEOUT="$(env_default DOCKER_CLIENT_TIMEOUT 300)"
  COMPOSE_HTTP_TIMEOUT="$(env_default COMPOSE_HTTP_TIMEOUT 300)"
  export DOCKER_CLIENT_TIMEOUT COMPOSE_HTTP_TIMEOUT
  if (( FRESH )); then
    step "Rebuilding containers without cache (compiles ngspice/iverilog/NVC; expect 15-40 min)"
    dc build --no-cache --pull
  else
    step "Building containers (first run compiles ngspice/iverilog/NVC; expect 15-40 min)"
    dc build
  fi
  ok "Images built"
}

# Clear build caches that survive container restarts (bind-mounted folders).
clear_caches() {
  (( FRESH )) || return 0
  step "Clearing frontend and static caches"
  dc down --remove-orphans >/dev/null 2>&1 || true
  # These folders are written by root inside the containers; remove from a container.
  docker run --rm -v "$ROOT_DIR:/w:z" docker.io/library/alpine:3 sh -c '
    rm -rf /w/eda-frontend/node_modules/.cache \
           /w/ArduinoFrontend/node_modules/.cache \
           /w/ArduinoFrontend/.angular \
           /w/esim-cloud-backend/static'
  ok "Cleared node_modules/.cache, Angular cache and collected static files"
}

# ---------------------------------------------------------------------------
# 5. Database
# ---------------------------------------------------------------------------
wait_for_db() {
  step "Starting Postgres and Redis"
  dc up -d db redis
  local user db waited=0
  user="$(env_get POSTGRES_USER)"; db="$(env_get POSTGRES_DB)"
  printf '  waiting for Postgres'
  until dc exec -T db pg_isready -q -U "$user" -d "$db" >/dev/null 2>&1; do
    if ! is_running db; then
      echo
      dc logs --tail 30 db || true
      die "Postgres container exited. If postgres_data was created by another Postgres major
     version (e.g. 13 on master vs 18 on develop), run: ./setup-dev.sh --reset"
    fi
    if (( waited >= DB_WAIT_SECS )); then
      echo; dc logs --tail 30 db || true
      die "Postgres not ready after ${DB_WAIT_SECS}s"
    fi
    printf '.'; sleep 3; waited=$((waited + 3))
  done
  echo; ok "Postgres is ready"
}

manage() { dc run --rm --no-deps -T django python manage.py "$@"; }

migrate_and_seed() {
  step "Applying migrations"
  # Some apps' migrations are generated rather than committed (see
  # esim-cloud-backend/migrations.sh), so mirror that before migrating.
  local apps=(authAPI workflowAPI publishAPI libAPI saveAPI simulationAPI ltiAPI chatbotAPI)
  manage makemigrations "${apps[@]}" >/dev/null
  manage makemigrations >/dev/null
  manage migrate --noinput
  ok "Database schema up to date"

  step "Collecting static files"
  if (( FRESH )); then
    manage collectstatic --noinput --clear >/dev/null
  else
    manage collectstatic --noinput >/dev/null
  fi
  ok "Static files collected"

  step "Seeding data"
  local seeded
  seeded="$(manage shell -c "from django.contrib.auth import get_user_model as g; print(g().objects.filter(username='${ADMIN_USER}').exists())" 2>/dev/null | tail -n1 | tr -d '\r')"
  if [[ "$seeded" == "True" ]]; then
    ok "Already seeded (user '${ADMIN_USER}' exists); skipping"
    return
  fi
  manage loaddata initial_setup
  manage createsuperuser_noinput --username="$ADMIN_USER" --password="$ADMIN_PASS"
  echo "  loading KiCad symbol libraries (takes a few minutes)"
  manage load_default_libs --username="$ADMIN_USER" --location=kicad-symbols/default/ --default
  manage load_default_libs --username="$ADMIN_USER" --location=kicad-symbols/additional/
  manage loaddata gallery_setup
  ok "Seeded: admin user, component libraries, gallery"
}

# ---------------------------------------------------------------------------
# 6. Start and wait
# ---------------------------------------------------------------------------
wait_http() {
  local name="$1" url="$2" timeout="$3" service="$4" waited=0
  printf '  waiting for %s (%s)' "$name" "$url"
  until curl -fsS -o /dev/null --max-time 5 "$url"; do
    if ! is_running "$service"; then
      echo; dc logs --tail 40 "$service" || true
      die "$service container stopped. See logs above (./setup-dev.sh --logs $service)."
    fi
    if (( waited >= timeout )); then
      echo; dc logs --tail 40 "$service" || true
      die "$name did not answer within ${timeout}s"
    fi
    printf '.'; sleep 5; waited=$((waited + 5))
  done
  echo; ok "$name is up"
}

start_stack() {
  step "Starting the full stack on ${BASE_URL}"
  if (( FRESH )); then dc up -d --force-recreate; else dc up -d; fi
  wait_http "Django API"       "http://localhost:${ESIM_DJANGO_PORT}/api/docs" "$BACKEND_WAIT_SECS"  django
  echo "  frontends run 'npm install' on first start; this can take 10+ minutes"
  wait_http "eSim frontend"    "${BASE_URL}/eda/"                "$FRONTEND_WAIT_SECS" eda-frontend
  wait_http "Arduino frontend" "${BASE_URL}/arduino/"            "$FRONTEND_WAIT_SECS" arduino-frontend
}

print_summary() {
  cat <<EOF

${C_GRN}eSim-Cloud is running.${C_OFF}

  eSim schematic editor  ${BASE_URL}/eda/
  Arduino on Cloud       ${BASE_URL}/arduino/
  API docs (Swagger)     ${BASE_URL}/api/docs
  Django admin           ${BASE_URL}/admin/   (${ADMIN_USER} / ${ADMIN_PASS})

  ./setup-dev.sh --test-only   run the test suites
  ./setup-dev.sh --logs django follow a service's logs
  ./setup-dev.sh --down        stop everything and free port ${HTTP_PORT} (data is kept)
EOF
}

# ---------------------------------------------------------------------------
# 7. Tests
# ---------------------------------------------------------------------------
run_tests() {
  local failed=()

  step "Backend tests (manage.py test)"
  if dc exec -T django python manage.py test --noinput; then ok "Backend tests passed"; else failed+=(backend); fi

  step "eSim frontend tests (Jest)"
  if dc exec -T -e CI=true eda-frontend npm test -- --watchAll=false; then ok "Frontend tests passed"; else failed+=(eda-frontend); fi

  if (( ${#failed[@]} )); then
    die "Failing suites: ${failed[*]}"
  fi
  ok "All test suites passed"
}

ensure_running() {
  for s in django eda-frontend; do
    is_running "$s" || die "$s is not running. Run ./setup-dev.sh first."
  done
}

# ---------------------------------------------------------------------------
# Reset
# ---------------------------------------------------------------------------
reset_data() {
  printf '\n%sWARNING:%s this permanently deletes your local database and Redis data\n' "$C_RED" "$C_OFF"
  echo "(postgres_data/, redis_data/, mysql_data/, esim-cloud-backend/file_storage/)."
  if (( ! ASSUME_YES )); then
    read -r -p "Type 'yes' to continue: " answer
    [[ "$answer" == "yes" ]] || die "Aborted."
  fi
  dc down --remove-orphans || true
  # Data dirs are owned by container users; delete them from inside a container.
  docker run --rm -v "$ROOT_DIR:/w:z" docker.io/library/alpine:3 sh -c \
    'rm -rf /w/postgres_data /w/redis_data /w/mysql_data /w/esim-cloud-backend/file_storage'
  ok "Local data removed"
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if [[ "$ACTION" == up || "$ACTION" == reset ]]; then ensure_env; fi
select_engine
case "$ACTION" in
  status)
    detect_compose; resolve_port; dc ps
    if [[ -n "$(running_http_port)" ]]; then print_summary; else warn "Not running"; fi ;;
  logs)
    detect_compose; resolve_port; dc logs -f --tail 100 ${LOG_SERVICE:+"$LOG_SERVICE"} ;;
  down)
    detect_compose; resolve_port
    step "Stopping the stack"
    dc down --remove-orphans
    ok "Stopped (data kept)"
    step "Checking port ${HTTP_PORT}"
    free_port "$HTTP_PORT" ;;
  test)
    detect_compose; resolve_port; ensure_running; run_tests ;;
  reset|up)
    check_prereqs
    if [[ "$ACTION" == "reset" ]]; then reset_data; fi
    prepare_dirs
    clear_caches
    build_images
    wait_for_db
    migrate_and_seed
    start_stack
    print_summary
    if (( RUN_TESTS )); then run_tests; fi
    ;;
esac
