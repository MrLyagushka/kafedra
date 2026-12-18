"""Пути и конфигурация окружения."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("KAFEDRA_DB") or os.path.join(ROOT, "kafedra.db")
# Telegram-бот: пустой токен = бот выключен, сайт работает как раньше
TG_TOKEN = os.environ.get("KAFEDRA_TG_TOKEN") or ""
SITE_URL = (os.environ.get("KAFEDRA_URL") or "").rstrip("/")


def uploads_dir(db_path=None):
    """Каталог файлов на диске: env KAFEDRA_UPLOADS или uploads/ рядом с БД."""
    env = os.environ.get("KAFEDRA_UPLOADS")
    if env:
        return env
    return os.path.join(os.path.dirname(os.path.abspath(db_path or DB_PATH)), "uploads")


def deploy_dir():
    """Каталог deploy/ со сборкой фронтенда, если в нём есть index.html."""
    d = os.path.join(ROOT, "deploy")
    return d if os.path.isfile(os.path.join(d, "index.html")) else None


def index_path():
    """index.html, который раздаётся на GET / (deploy-сборка приоритетнее корневой)."""
    d = deploy_dir()
    return os.path.join(d, "index.html") if d else os.path.join(ROOT, "index.html")
