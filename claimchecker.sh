#!/usr/bin/env bash
# Expense Claim Checker - one script to set up, start, check and stop everything.
# Walkthrough: TUTORIAL.md.   Usage: ./claimchecker.sh <command>   (no command = help)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

API=http://localhost:8000
UI=http://localhost:8501
OLLAMA=http://localhost:11434
LOCAL_DIR=.local          # no-Docker mode: conda env, Postgres data dir, logs, pids (gitignored)
LOCAL_PG_PORT=5433        # so it never collides with the db container on 5432

# ---- output helpers -------------------------------------------------------------------------------------------
c() { printf '\033[%sm%s\033[0m\n' "$1" "$2"; }
step() { c "1;36" "==> $*"; }
ok()   { c "32" "  ✓ $*"; }
warn() { c "33" "  ! $*"; }
die()  { c "31" "  ✗ $*"; exit 1; }
confirm() { local a; read -r -p "  ? $1 [y/N] " a; [[ "$a" == [yY]* ]]; }

load_env() {
  if [[ ! -f .env ]]; then cp .env.example .env; ok "created .env from .env.example"; fi
  set -a; # shellcheck disable=SC1091
  source .env; set +a
  LLM_MODEL=${LLM_MODEL:-qwen2.5:3b}; EMBED_MODEL=${EMBED_MODEL:-nomic-embed-text}
}

# ---- docker ---------------------------------------------------------------------------------------------------
DOCKER=(docker)
pick_docker() {
  command -v docker >/dev/null || die "Docker is not installed. Run: ./claimchecker.sh setup"
  if docker info >/dev/null 2>&1; then DOCKER=(docker); return; fi
  if docker info 2>&1 | grep -qi "permission denied"; then
    warn "your session is not in the 'docker' group yet (log out and back in to fix); using sudo for now"
    DOCKER=(sudo docker)
    "${DOCKER[@]}" info >/dev/null 2>&1 || die "Docker daemon is not running: sudo systemctl start docker"
    return
  fi
  die "Docker daemon is not running: sudo systemctl start docker"
}
compose() { "${DOCKER[@]}" compose "$@"; }

# ---- ollama ---------------------------------------------------------------------------------------------------
ollama_up() { curl -fsS -m 3 "$OLLAMA/api/version" >/dev/null 2>&1; }
ollama_generates() {  # the real health check: /api/version answers even when the model runner is stuck
  curl -fsS -m "${1:-90}" "$OLLAMA/api/generate" \
    -d "{\"model\":\"$LLM_MODEL\",\"prompt\":\"hi\",\"stream\":false,\"options\":{\"num_predict\":1}}" >/dev/null 2>&1
}
ollama_listens_everywhere() { ss -ltn 'sport = :11434' 2>/dev/null | grep -qE '(\*|0\.0\.0\.0|\[::\]):11434'; }
have_model() { ollama list 2>/dev/null | awk 'NR>1{print $1}' | grep -qE "^$1(:latest)?$"; }

LLM_OK=0
regex_only() {  # keep the app fast when the LLM can't answer: no 60 s timeouts per claim
  export EXTRACTOR_MODE=regex LLM_EXPLAIN=false
  warn "starting in regex-only mode (no LLM extraction/explanations). Fix Ollama, then run the start command again."
}

check_ollama() {  # $1 = "docker" when containers must reach it
  step "Checking Ollama (local LLM)"
  if ! command -v ollama >/dev/null; then
    warn "Ollama is not installed (see TUTORIAL.md step 2)"; regex_only; return
  fi
  if ! ollama_up; then
    warn "Ollama is not running"
    confirm "Start it now? (sudo systemctl start ollama)" && sudo systemctl start ollama && sleep 3
    ollama_up || { warn "still not reachable"; regex_only; return; }
  fi
  ok "Ollama is running"
  for m in "$LLM_MODEL" "$EMBED_MODEL"; do
    if have_model "$m"; then ok "model $m present"; else step "Pulling $m (one-time download)"; ollama pull "$m"; fi
  done
  printf '  … test generation (first call loads the model, can take ~20 s)\n'
  if ollama_generates 90; then
    ok "model answers"; LLM_OK=1
  else
    warn "Ollama is up but the model does not answer (stuck runner)"
    if confirm "Restart Ollama? (sudo systemctl restart ollama)"; then
      sudo systemctl restart ollama; sleep 3
      if ollama_generates 90; then ok "model answers after restart"; LLM_OK=1; else warn "still stuck"; fi
    fi
  fi
  if [[ "${1:-}" == docker ]] && ! ollama_listens_everywhere; then
    warn "Ollama only listens on 127.0.0.1, so the app container cannot reach it."
    warn "Fix once with: ./claimchecker.sh setup   (step 'Ollama listen address')"
    LLM_OK=0
  fi
  if [[ $LLM_OK == 0 ]]; then regex_only; fi
}

# ---- commands -------------------------------------------------------------------------------------------------
cmd_setup() {
  step "One-time setup (each step asks before using sudo)"
  load_env

  if command -v docker >/dev/null; then
    ok "Docker installed ($(docker --version | cut -d, -f1))"
  elif confirm "Install Docker Engine + compose plugin from Docker's official apt repository?"; then
    sudo apt-get update
    sudo apt-get install -y ca-certificates curl
    sudo install -m 0755 -d /etc/apt/keyrings
    sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    sudo chmod a+r /etc/apt/keyrings/docker.asc
    # shellcheck disable=SC1091
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" \
      | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
    sudo apt-get update
    sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    ok "Docker installed"
  else
    warn "skipped Docker (you can still use: ./claimchecker.sh local)"
  fi
  if command -v docker >/dev/null && ! id -nG | grep -qw docker; then
    if confirm "Add $USER to the 'docker' group so docker works without sudo?"; then
      sudo usermod -aG docker "$USER"; warn "log out and back in (or reboot) for this to take effect"
    fi
  fi

  if command -v ollama >/dev/null; then
    ok "Ollama installed ($(ollama --version 2>/dev/null | head -1))"
  else
    warn "Ollama is not installed. Install it with:  curl -fsSL https://ollama.com/install.sh | sh   then re-run setup"
  fi

  if command -v ollama >/dev/null; then
    step "Ollama listen address"
    if ollama_listens_everywhere; then
      ok "Ollama already listens on all interfaces"
    elif confirm "Let containers reach Ollama (systemd drop-in: OLLAMA_HOST=0.0.0.0, then restart Ollama)?"; then
      sudo mkdir -p /etc/systemd/system/ollama.service.d
      printf '[Service]\nEnvironment="OLLAMA_HOST=0.0.0.0"\n' \
        | sudo tee /etc/systemd/system/ollama.service.d/10-claimchecker-host.conf >/dev/null
      sudo systemctl daemon-reload && sudo systemctl restart ollama && sleep 3
      ok "Ollama restarted, listening on 0.0.0.0:11434"
    fi
    if systemctl is-active --quiet ufw; then
      step "Firewall (ufw is active)"
      warn "ufw blocks the app container -> host Ollama traffic unless a rule allows it."
      if confirm "Allow Docker networks (172.16.0.0/12) to reach port 11434? (LAN stays blocked)"; then
        sudo ufw allow from 172.16.0.0/12 to any port 11434 proto tcp comment 'claimchecker: docker -> ollama'
        ok "ufw rule added"
      fi
    elif ollama_listens_everywhere; then
      warn "no active firewall: other machines on your network can reach Ollama on port 11434"
    fi
    check_ollama
  fi
  step "Setup done. Next: ./claimchecker.sh up"
}

port_in_use() { ss -ltn "sport = :$1" 2>/dev/null | grep -q LISTEN; }

cmd_up() {
  load_env
  pick_docker
  check_ollama docker
  step "Checking ports 8000 / 8501 / 5432"
  if [[ -z "$(compose ps -q 2>/dev/null)" ]]; then
    for p in 8000 8501 5432; do
      port_in_use "$p" && die "port $p is already in use (another server? '$0 local-stop' if it's local mode): $(ss -ltnp "sport = :$p" | tail -1)"
    done
  fi
  ok "ports free"
  step "Building and starting containers (first build downloads images, a few minutes)"
  GIT_SHA=$(git rev-parse --short HEAD 2>/dev/null || echo dev) compose up -d --build
  wait_ready
  compose ps
  echo; ok "Dashboard:  $UI"; ok "API docs:   $API/docs"
  command -v xdg-open >/dev/null && xdg-open "$UI" >/dev/null 2>&1 || true
}

wait_ready() {
  step "Waiting for the app (loads 50k history + policy index on first start)"
  local i status
  for i in $(seq 1 120); do
    status=$(curl -fsS -m 3 "$API/ready" 2>/dev/null || true)
    if [[ -n "$status" ]] && curl -fsS -m 3 "$UI/_stcore/health" >/dev/null 2>&1; then
      ok "ready: $status"
      [[ "$status" == *'"ollama":false'* ]] && warn "app cannot reach Ollama -> regex-only. See TUTORIAL.md troubleshooting."
      return
    fi
    sleep 5; printf '.'
  done
  echo; warn "app not ready after 10 minutes - last log lines:"; compose logs --tail 40 app || true; exit 1
}

cmd_status() {
  load_env
  step "Containers"; pick_docker; compose ps || true
  step "API";  curl -fsS -m 5 "$API/ready" && echo || warn "API not reachable at $API"
  step "Ollama"
  if ollama_up; then
    ollama_generates 30 && ok "model answers" || warn "model does not answer (try: sudo systemctl restart ollama)"
    ollama_listens_everywhere && ok "listens on all interfaces" || warn "listens on 127.0.0.1 only (containers can't reach it)"
  else
    warn "Ollama not running"
  fi
}

cmd_down()  { pick_docker; compose down; ok "stopped (data kept in the pgdata volume)"; }
cmd_reset() {
  pick_docker
  confirm "Delete ALL database data (claims, decisions, history volume)? This cannot be undone." || exit 0
  compose down -v; ok "containers and volume removed; next 'up' starts from scratch"
}
cmd_logs()  { pick_docker; compose logs -f --tail 100 "${1:-app}"; }

run_in_app() {  # run a command in a throwaway app container with the repo mounted (no host Python needed)
  load_env; pick_docker
  compose run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/app app "$@"
}
cmd_test() { run_in_app sh -c "ruff check ai database data backend frontend evaluation tests && pytest -q"; }
cmd_eval() { run_in_app python -m evaluation.evaluate "$@"; }

# ---- local mode: no Docker (conda env with Python 3.11 + PostgreSQL 16 + pgvector) -----------------------------
find_conda() {
  local c
  for c in "$(command -v conda 2>/dev/null || true)" ~/anaconda3/condabin/conda ~/miniconda3/condabin/conda ~/miniforge3/condabin/conda; do
    [[ -n "$c" && -x "$c" ]] && { echo "$c"; return; }
  done
  die "local mode needs conda (Anaconda/Miniconda). Or install Docker: ./claimchecker.sh setup"
}

cmd_local() {
  load_env
  local env="$LOCAL_DIR/env" pg="$LOCAL_DIR/pgdata" logs="$LOCAL_DIR/logs"
  mkdir -p "$logs"
  if [[ ! -x "$env/bin/python" ]]; then
    step "Creating $env (Python 3.11 + PostgreSQL 16 + pgvector; one-time, a few minutes)"
    "$(find_conda)" create -y -q -p "$env" -c conda-forge python=3.11 postgresql=16 pgvector
  fi
  "$env/bin/python" -m pip install -q -r requirements.txt
  ok "environment ready"

  step "PostgreSQL on 127.0.0.1:$LOCAL_PG_PORT"
  [[ -d "$pg" ]] || "$env/bin/initdb" -D "$pg" -U "$POSTGRES_USER" --auth=trust >/dev/null
  if ! "$env/bin/pg_ctl" -D "$pg" status >/dev/null 2>&1; then
    "$env/bin/pg_ctl" -D "$pg" -o "-p $LOCAL_PG_PORT -k '' -h 127.0.0.1" -l "$logs/postgres.log" start >/dev/null
    sleep 2
  fi
  "$env/bin/psql" -h 127.0.0.1 -p "$LOCAL_PG_PORT" -U "$POSTGRES_USER" -d postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname='$POSTGRES_DB'" | grep -q 1 \
    || "$env/bin/createdb" -h 127.0.0.1 -p "$LOCAL_PG_PORT" -U "$POSTGRES_USER" "$POSTGRES_DB"
  ok "database running"

  check_ollama
  export DATABASE_URL="postgresql://$POSTGRES_USER@127.0.0.1:$LOCAL_PG_PORT/$POSTGRES_DB" PYTHONPATH=. API_URL=$API
  step "Loading data + policy index"
  "$env/bin/python" -m database.load_data
  "$env/bin/python" -m ai.retriever index
  for p in 8000 8501; do port_in_use "$p" && die "port $p is in use - stop it first ($0 local-stop / $0 down)"; done
  step "Starting API (:8000) and dashboard (:8501); logs in $logs/"
  nohup "$env/bin/uvicorn" backend.main:app --host 127.0.0.1 --port 8000 >"$logs/api.log" 2>&1 & echo $! >"$LOCAL_DIR/api.pid"
  nohup "$env/bin/streamlit" run frontend/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true \
    >"$logs/ui.log" 2>&1 & echo $! >"$LOCAL_DIR/ui.pid"
  wait_ready_local
  ok "Dashboard:  $UI"; ok "API docs:   $API/docs"; ok "Stop with:  $0 local-stop"
  command -v xdg-open >/dev/null && xdg-open "$UI" >/dev/null 2>&1 || true
}

wait_ready_local() {
  local i
  for i in $(seq 1 60); do
    curl -fsS -m 3 "$API/ready" >/dev/null 2>&1 && curl -fsS -m 3 "$UI/_stcore/health" >/dev/null 2>&1 \
      && { ok "ready: $(curl -fsS -m 3 "$API/ready")"; return; }
    sleep 2
  done
  warn "not ready after 2 minutes - see $LOCAL_DIR/logs/api.log and ui.log"; exit 1
}

cmd_local_stop() {
  local f
  for f in "$LOCAL_DIR/api.pid" "$LOCAL_DIR/ui.pid"; do
    [[ -f "$f" ]] && { kill "$(cat "$f")" 2>/dev/null || true; rm -f "$f"; }
  done
  [[ -x "$LOCAL_DIR/env/bin/pg_ctl" && -d "$LOCAL_DIR/pgdata" ]] \
    && "$LOCAL_DIR/env/bin/pg_ctl" -D "$LOCAL_DIR/pgdata" stop >/dev/null 2>&1 || true
  ok "local mode stopped (data kept in $LOCAL_DIR/pgdata)"
}

usage() {
  cat <<EOF
Expense Claim Checker - ./claimchecker.sh <command>

  setup        one-time: install Docker, let containers reach Ollama, firewall rule, pull models
  up           build + start both containers (db, app), wait until ready, open the dashboard
  status       containers, API readiness, and whether the LLM actually answers
  logs [svc]   follow logs (default: app; or: db)
  down         stop containers (keeps data)
  reset        stop and DELETE the database volume
  test         lint + tests inside the app container (DB tests included)
  eval [args]  evaluation inside the app container, e.g.  ./claimchecker.sh eval --dev-only

  local        no Docker: run everything on this machine (conda env + local PostgreSQL)
  local-stop   stop local mode

Dashboard $UI · API docs $API/docs · walkthrough in TUTORIAL.md
EOF
}

case "${1:-help}" in
  setup) cmd_setup ;;
  up|start) cmd_up ;;
  status) cmd_status ;;
  logs) shift; cmd_logs "${1:-app}" ;;
  down|stop) cmd_down ;;
  reset) cmd_reset ;;
  test) cmd_test ;;
  eval) shift; cmd_eval "$@" ;;
  local) cmd_local ;;
  local-stop) cmd_local_stop ;;
  *) usage ;;
esac
