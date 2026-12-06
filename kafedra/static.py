"""Раздача статики: index.html (deploy-сборка приоритетнее) и её ассеты.

При наличии deploy/ неизвестные не-API пути получают SPA-fallback на
deploy/index.html; неизвестные /api/* пути статикой НЕ обслуживаются
(их 404 JSON формирует диспетчер маршрутов).
"""
import mimetypes
import os

from . import config

# Гарантированные MIME для веб-ассетов (mimetypes на NixOS знает не все).
_MIME = {
    ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript",
    ".css": "text/css", ".json": "application/json", ".map": "application/json",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".ico": "image/x-icon", ".woff": "font/woff", ".woff2": "font/woff2",
    ".ttf": "font/ttf", ".otf": "font/otf", ".txt": "text/plain",
    ".wasm": "application/wasm",
}


def _ctype(full):
    ext = os.path.splitext(full)[1].lower()
    ctype = _MIME.get(ext) or mimetypes.guess_type(full)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype in ("application/javascript", "application/json",
                                              "image/svg+xml"):
        ctype += "; charset=utf-8"
    return ctype


def _index():
    with open(config.index_path(), "rb") as f:
        return f.read(), "text/html; charset=utf-8"


def resolve(path):
    """(bytes, content-type) для статического пути или None (тогда → маршруты)."""
    if path.startswith("/api/"):
        return None
    if path in ("/", "/index.html"):
        return _index()
    d = config.deploy_dir()
    if not d:
        return None
    rel = path.lstrip("/")
    if rel:
        full = os.path.realpath(os.path.join(d, rel))
        if full.startswith(os.path.realpath(d) + os.sep) and os.path.isfile(full):
            with open(full, "rb") as f:
                return f.read(), _ctype(full)
    # SPA-fallback: неизвестный не-API путь → index.html сборки
    return _index()
