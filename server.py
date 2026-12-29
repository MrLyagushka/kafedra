#!/usr/bin/env python3
"""Кафедра — бэкенд платформы для репетиторов. Точка входа.

Стандартная библиотека Python: http.server + sqlite3. Логика — в пакете kafedra/.
Запуск: python3 server.py [--port 8000] [--host 127.0.0.1]
CLI-аргументы приоритетнее env KAFEDRA_PORT/KAFEDRA_HOST; база — KAFEDRA_DB
(или kafedra.db рядом со скриптом).
"""
import argparse
import json
import os
import shutil
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from kafedra import handlers, ratelimit, reminders, static, tg
from kafedra.config import DB_PATH
from kafedra.context import Ctx
from kafedra.db import conn, init_db
from kafedra.helpers import ApiError, RawResponse


class Handler(BaseHTTPRequestHandler):
    server_version = "Kafedra/1.0"

    def log_message(self, fmt, *args):
        pass

    # ---------- helpers ----------
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None, path=None):
        if path is not None:
            # стриминг файла с диска (uploads/), без загрузки в память
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(os.path.getsize(path)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                with open(path, "rb") as f:
                    shutil.copyfileobj(f, self.wfile, 64 * 1024)
            except (BrokenPipeError, ConnectionResetError, FileNotFoundError):
                pass
            return
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 60_000_000:
            raise ApiError("Слишком большой запрос", 413)
        try:
            parsed = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            raise ApiError("Некорректный JSON")
        if not isinstance(parsed, dict):
            raise ApiError("Некорректный JSON")
        return parsed

    # ---------- routing ----------
    def do_GET(self):
        path = urlparse(self.path).path
        try:
            resp = static.resolve(path)
        except OSError:
            resp = None
        if resp is not None:
            return self._send(200, resp[0], resp[1])
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method):
        parsed = urlparse(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        try:
            handler, params = handlers.resolve(method, path)
            if handler is None:
                raise ApiError("Неизвестный метод API" if method == "POST" else "Не найдено", 404)
            if method == "POST" and path in ("/api/login", "/api/register", "/api/demo"):
                ratelimit.check(self.client_address[0])
            body = self._body() if method == "POST" else {}
            c = conn()
            try:
                result = handler(Ctx(c, body, params, query, self.headers))
                c.commit()
            finally:
                c.close()
            if isinstance(result, RawResponse):
                return self._send(200, result.data, result.ctype, result.headers, path=result.path)
            return self._send(200, result)
        except ApiError as e:
            return self._send(e.code, {"error": str(e)})
        except sqlite3.IntegrityError:
            return self._send(400, {"error": "Конфликт данных (возможно, уже существует)"})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            return self._send(500, {"error": f"Внутренняя ошибка: {e}"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--host", default=None)
    args = ap.parse_args()
    port = args.port if args.port is not None else int(os.environ.get("KAFEDRA_PORT") or 8000)
    host = args.host if args.host is not None else (os.environ.get("KAFEDRA_HOST") or "127.0.0.1")
    init_db()
    tg.start()
    reminders.start()
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"Кафедра: http://{host}:{port} (база: {DB_PATH})")
    srv.serve_forever()


if __name__ == "__main__":
    main()
