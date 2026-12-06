"""Пароли (pbkdf2 + прозрачный рехеш старых форматов), сессии с TTL, авторизация."""
import hashlib
import hmac
import secrets

from .helpers import ApiError, now_ms

PBKDF2_ITERATIONS = 200_000
SESSION_TTL_MS = 30 * 86400 * 1000  # 30 дней


def hash_pass(pw, salt=None):
    """Новый формат: pbkdf2$<iterations>$<salt_hex>$<hash_hex>."""
    salt = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt),
                                 PBKDF2_ITERATIONS)
    return f"pbkdf2${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def _legacy_ok(pw, stored):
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


def check_pass(pw, stored):
    """Различает версии: pbkdf2$…, legacy:… (djb2), старый salt$sha256."""
    if stored.startswith("pbkdf2$"):
        try:
            _, it, salt, digest = stored.split("$", 3)
            expect = hashlib.pbkdf2_hmac("sha256", pw.encode(),
                                         bytes.fromhex(salt), int(it))
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(expect.hex(), digest)
    if stored.startswith("legacy:"):
        return _legacy_ok(pw, stored)
    if "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    return hmac.compare_digest(
        hashlib.sha256((salt + pw).encode()).hexdigest(), digest)


def needs_rehash(stored):
    """Старые форматы (sha256+соль, legacy) обновляются при успешном входе."""
    return not stored.startswith("pbkdf2$")


def new_session(c, user_id):
    token = secrets.token_hex(24)
    now = now_ms()
    c.execute("INSERT INTO sessions VALUES(?,?,?,?)",
              (token, user_id, now, now + SESSION_TTL_MS))
    return {"token": token}


def authenticate(c, headers, token_override=None):
    """Authorization: Bearer <token> (или ?token= для файлов) → строка users.

    Протухший токен → 401, строка сессии удаляется (чистка при обращении).
    """
    h = headers.get("Authorization") or ""
    token = token_override or (h[7:] if h.startswith("Bearer ") else None)
    if not token:
        raise ApiError("Требуется вход", 401)
    s = c.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
    if not s:
        raise ApiError("Сессия истекла — войдите снова", 401)
    if s["expires_at"] is not None and s["expires_at"] <= now_ms():
        c.execute("DELETE FROM sessions WHERE token=?", (token,))
        c.commit()
        raise ApiError("Сессия истекла — войдите снова", 401)
    row = c.execute("SELECT * FROM users WHERE id=?", (s["user_id"],)).fetchone()
    if not row:
        raise ApiError("Сессия истекла — войдите снова", 401)
    return row
