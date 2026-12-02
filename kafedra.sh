#!/usr/bin/env bash
# Кафедра — управление сервером без сборки: run|start|stop|restart|status|logs|backup
set -euo pipefail
cd "$(dirname "$0")"

PORT="${KAFEDRA_PORT:-8000}"
HOST="${KAFEDRA_HOST:-127.0.0.1}"
DB="${KAFEDRA_DB:-$PWD/kafedra.db}"
RUN_DIR=".run"
LOG_DIR="logs"
PID_FILE="$RUN_DIR/kafedra.pid"
LOG_FILE="$LOG_DIR/kafedra.log"
mkdir -p "$RUN_DIR" "$LOG_DIR"

pid() { [ -f "$PID_FILE" ] && cat "$PID_FILE" || true; }
alive() { local p; p="$(pid)"; [ -n "$p" ] && kill -0 "$p" 2>/dev/null; }

ready() {
  python3 - "$PORT" <<'PY'
import sys, urllib.request, urllib.error
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with op.open(f"http://127.0.0.1:{sys.argv[1]}/api/state", timeout=2) as r:
        sys.exit(0 if r.status in (200, 401) else 1)
except urllib.error.HTTPError as e:
    sys.exit(0 if e.code in (200, 401) else 1)
except Exception:
    sys.exit(1)
PY
}

case "${1:-help}" in
  run)
    exec python3 server.py --host "$HOST" --port "$PORT"
    ;;
  start)
    if alive; then echo "Уже запущен (pid $(pid)), http://$HOST:$PORT"; exit 0; fi
    nohup python3 server.py --host "$HOST" --port "$PORT" >>"$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    for _ in $(seq 1 30); do
      if ready; then
        echo "Запущен: pid $(pid), http://$HOST:$PORT, лог: $LOG_FILE"
        exit 0
      fi
      if ! alive; then echo "Сервер не стартовал, смотрите $LOG_FILE"; exit 1; fi
      sleep 0.3
    done
    echo "Сервер не ответил за 9 с, смотрите $LOG_FILE"; exit 1
    ;;
  stop)
    if ! alive; then echo "Не запущен"; rm -f "$PID_FILE"; exit 0; fi
    p="$(pid)"
    kill "$p"
    for _ in $(seq 1 20); do alive || break; sleep 0.25; done
    if alive; then kill -9 "$p"; fi
    rm -f "$PID_FILE"
    echo "Остановлен"
    ;;
  restart)
    "$0" stop
    "$0" start
    ;;
  status)
    if alive; then echo "running (pid $(pid)), http://$HOST:$PORT"; else echo "stopped"; fi
    ;;
  logs)
    touch "$LOG_FILE"
    tail -n 100 -f "$LOG_FILE"
    ;;
  backup)
    KAFEDRA_DB="$DB" python3 - <<'PY'
import datetime, os, sqlite3
os.makedirs("backups", exist_ok=True)
name = f"backups/kafedra-{datetime.datetime.now():%Y%m%d-%H%M%S}.db"
src = sqlite3.connect(os.environ["KAFEDRA_DB"])
dst = sqlite3.connect(name)
with dst:
    src.backup(dst)
dst.close(); src.close()
print("Бэкап:", name)
PY
    ;;
  *)
    echo "Использование: $0 {run|start|stop|restart|status|logs|backup}"
    echo "Переменные: KAFEDRA_PORT (8000), KAFEDRA_HOST (127.0.0.1), KAFEDRA_DB (kafedra.db)"
    exit 1
    ;;
esac
