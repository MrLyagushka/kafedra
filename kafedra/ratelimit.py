"""In-memory rate-limit auth-эндпоинтов: по IP, на процесс.

Лимит: 120 запросов за скользящее окно 60 с, суммарно по
/api/login + /api/register + /api/demo. Запас выбран под тестовый прогон
(до ~60 регистраций с 127.0.0.1 на класс, у каждого класса свой процесс),
при этом быстрый перебор паролей отсекается. Превышение → 429 {"error"}.
"""
import threading
import time
from collections import deque

from .helpers import ApiError

WINDOW_S = 60.0
MAX_REQUESTS = 120

_lock = threading.Lock()
_hits = {}


def check(ip):
    """Учесть запрос; при превышении лимита поднять ApiError(429)."""
    now = time.monotonic()
    with _lock:
        q = _hits.setdefault(ip, deque())
        while q and q[0] <= now - WINDOW_S:
            q.popleft()
        if len(q) >= MAX_REQUESTS:
            raise ApiError("Слишком много запросов — попробуйте через минуту", 429)
        q.append(now)
