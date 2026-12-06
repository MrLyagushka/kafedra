"""Пароли (включая legacy-хеш), сессии и авторизация запроса."""
import hashlib
import secrets

from .helpers import ApiError, now_ms


def hash_pass(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + "$" + hashlib.sha256((salt + pw).encode()).hexdigest()


def check_pass(pw, stored):
    if stored.startswith("legacy:"):
        h = 5381
        for ch in pw:
            h = ((h << 5) + h + ord(ch)) & 0xFFFFFFFF
        digits = "0123456789abcdefghijklmnopqrstuvwxyz"
        s = ""
        n = h
        while n:
            s = digits[n % 36] + s
            n //= 36
        return stored == "legacy:h" + s
    salt, digest = stored.split("$", 1)
    return hashlib.sha256((salt + pw).encode()).hexdigest() == digest


def new_session(c, user_id):
    token = secrets.token_hex(24)
    c.execute("INSERT INTO sessions VALUES(?,?,?)", (token, user_id, now_ms()))
    return {"token": token}


def authenticate(c, headers, token_override=None):
    """Authorization: Bearer <token> (или ?token= для файлов) → строка users."""
    h = headers.get("Authorization") or ""
    token = token_override or (h[7:] if h.startswith("Bearer ") else None)
    if not token:
        raise ApiError("Требуется вход", 401)
    row = c.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?",
        (token,)).fetchone()
    if not row:
        raise ApiError("Сессия истекла — войдите снова", 401)
    return row
