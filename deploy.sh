#!/usr/bin/env bash
# Кафедра — установка на сервер ОДНИМ скриптом, без сборки.
#   sudo ./deploy.sh example.com        — systemd-сервис kafedra + сайт в Caddy
#   ./deploy.sh                         — без root: фоновый запуск + подсказка по Caddy
# Требуется только python3 (stdlib). Никаких зависимостей и шагов сборки нет.
set -euo pipefail
cd "$(dirname "$0")"

DOMAIN="${1:-${KAFEDRA_DOMAIN:-}}"
PORT="${KAFEDRA_PORT:-8000}"

command -v python3 >/dev/null 2>&1 || { echo "Ошибка: нужен python3 (>=3.8)"; exit 1; }
python3 -m py_compile server.py
chmod +x kafedra.sh deploy.sh

if [ "$(id -u)" = "0" ] && command -v systemctl >/dev/null 2>&1; then
  UNIT=/etc/systemd/system/kafedra.service
  cat > "$UNIT" <<EOF
[Unit]
Description=Kafedra — платформа для репетиторов
After=network.target

[Service]
Type=simple
WorkingDirectory=$PWD
Environment=KAFEDRA_DB=$PWD/kafedra.db
ExecStart=$(command -v python3) $PWD/server.py --host 127.0.0.1 --port $PORT
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now kafedra
  echo "Сервис kafedra установлен и запущен (systemctl status kafedra)"

  if command -v caddy >/dev/null 2>&1; then
    if [ -n "$DOMAIN" ]; then
      mkdir -p /etc/caddy
      touch /etc/caddy/Caddyfile
      if grep -qE "^${DOMAIN//./\\.}[[:space:]]*\{" /etc/caddy/Caddyfile; then
        echo "Сайт $DOMAIN уже есть в /etc/caddy/Caddyfile — не трогаю"
      else
        printf '\n%s {\n\tencode gzip\n\treverse_proxy 127.0.0.1:%s\n}\n' "$DOMAIN" "$PORT" >> /etc/caddy/Caddyfile
        echo "Сайт $DOMAIN добавлен в /etc/caddy/Caddyfile"
      fi
      caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
      systemctl reload caddy 2>/dev/null || systemctl restart caddy
      echo "Caddy перечитал конфиг: https://$DOMAIN"
    else
      echo "Домен не задан — Caddy не настроен. Повторите: sudo ./deploy.sh example.com"
    fi
  else
    echo "caddy не найден. Установите: https://caddyserver.com/docs/install — затем повторите deploy.sh"
  fi
else
  echo "Нет root/systemd — запускаю в фоне через kafedra.sh"
  ./kafedra.sh restart
  echo
  echo "Добавьте в /etc/caddy/Caddyfile (или используйте Caddyfile из репозитория):"
  printf '%s {\n\tencode gzip\n\treverse_proxy 127.0.0.1:%s\n}\n' "${DOMAIN:-your.domain.example}" "$PORT"
  echo "и выполните: caddy reload --config /etc/caddy/Caddyfile"
fi
