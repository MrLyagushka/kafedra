# Кафедра — управление без сборки. Установка на сервер: make install DOMAIN=example.com
.PHONY: run start stop restart status logs backup install check help

run start stop restart status logs backup:
	./kafedra.sh $@

install:
	./deploy.sh $(DOMAIN)

check:
	python3 -m compileall -q server.py kafedra
	@echo "server.py + kafedra/: синтаксис OK"

help:
	@echo "make run      — сервер в foreground"
	@echo "make start    — запуск в фоне (nohup, pid в .run/)"
	@echo "make stop     — остановка"
	@echo "make restart  — перезапуск"
	@echo "make status   — статус"
	@echo "make logs     — хвост лога (follow)"
	@echo "make backup   — бэкап SQLite в backups/"
	@echo "make install DOMAIN=example.com — systemd-сервис + сайт Caddy (нужен root)"
	@echo "make check    — проверка синтаксиса"
