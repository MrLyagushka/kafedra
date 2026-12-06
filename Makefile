# Кафедра — управление через Docker (compose). Установка: make install DOMAIN=example.com
.PHONY: run start stop restart status logs backup install check help

run:
	docker compose up --build

start:
	docker compose up -d --build

stop:
	docker compose down

restart:
	docker compose restart

rebuild:
        docker compose down
        docker system prune -a -f
        docker compose up -d --build

status:
	docker compose ps

logs:
	docker compose logs -f --tail=100

backup:
	docker compose exec -T kafedra python3 -c "import datetime,os,sqlite3;os.makedirs('/data/backups',exist_ok=True);n=f'/data/backups/kafedra-{datetime.datetime.now():%Y%m%d-%H%M%S}.db';s=sqlite3.connect('/data/kafedra.db');d=sqlite3.connect(n);s.backup(d);d.close();s.close();print('Бэкап:',n)"

install:
	mkdir -p data
	docker compose up -d --build

check:
	python3 -m compileall -q server.py kafedra
	@echo "server.py + kafedra/: синтаксис OK"

help:
	@echo "make run      — docker compose up (foreground)"
	@echo "make start    — docker compose up -d --build"
	@echo "make stop     — docker compose down"
	@echo "make restart  — docker compose restart"
	@echo "make status   — docker compose ps"
	@echo "make logs     — хвост лога (follow)"
	@echo "make backup   — консистентный бэкап SQLite в data/backups/"
	@echo "make install  — контейнер kafedra (нужен docker); TLS — хостовый Caddy"
	@echo "make check    — проверка синтаксиса"
