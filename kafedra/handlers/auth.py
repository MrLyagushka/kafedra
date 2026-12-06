"""Регистрация, вход, выход, демо-вход и legacy-миграция."""
import json
import re

from ..auth import check_pass, hash_pass, needs_rehash, new_session
from ..helpers import ApiError, notify, now_ms, uid
from ..state import seed_demo


def register(ctx):
    c, b = ctx.c, ctx.body
    name = str(b.get("name") or "").strip()
    email = str(b.get("email") or "").strip().lower()
    pw = str(b.get("pass") or "")
    role = b.get("role")
    if len(name) < 2:
        raise ApiError("Укажите имя и фамилию")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ApiError("Некорректный email")
    if len(pw) < 6:
        raise ApiError("Пароль — минимум 6 символов")
    if role not in ("tutor", "student"):
        raise ApiError("Выберите роль")
    if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        raise ApiError("Этот email уже зарегистрирован. Войдите.")
    uid_ = uid()
    c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
              (uid_, name, email, hash_pass(pw), role, now_ms()))
    notify(c, uid_, "Добро пожаловать! Создайте первый курс и поделитесь кодом с учениками." if role == "tutor"
           else "Добро пожаловать! Подключитесь к курсу по коду от репетитора.")
    return new_session(c, uid_)


def login(ctx):
    c, b = ctx.c, ctx.body
    email = str(b.get("email") or "").strip().lower()
    row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row or not check_pass(str(b.get("pass") or ""), row["pass"]):
        raise ApiError("Неверный email или пароль", 401)
    # прозрачный рехеш: legacy и старый sha256-формат → pbkdf2
    if needs_rehash(row["pass"]):
        c.execute("UPDATE users SET pass=? WHERE id=?",
                  (hash_pass(str(b.get("pass"))), row["id"]))
    return new_session(c, row["id"])


def logout(ctx):
    user = ctx.auth()  # без токена / с протухшим токеном → 401
    h = ctx.headers.get("Authorization") or ""
    ctx.c.execute("DELETE FROM sessions WHERE token=? AND user_id=?", (h[7:], user["id"]))
    return {"ok": True}


def demo(ctx):
    c = ctx.c
    seed_demo(c)
    email = "demo@kafedra.ru" if ctx.body.get("role") == "tutor" else "student@kafedra.ru"
    row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    return new_session(c, row["id"])


def migrate(ctx):
    c, b = ctx.c, ctx.body
    if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return {"ok": True, "skipped": True}
    for u in b.get("users", []):
        c.execute("INSERT OR IGNORE INTO users VALUES(?,?,?,?,?,?)",
                  (u["id"], u["name"], u["email"], "legacy:" + u["pass"], u["role"],
                   u.get("createdAt", now_ms())))
    for x in b.get("courses", []):
        c.execute("INSERT OR IGNORE INTO courses VALUES(?,?,?,?,?,?,?)",
                  (x["id"], x["tutorId"], x["title"], x["subject"], x.get("desc", ""),
                   x["code"], x.get("createdAt", now_ms())))
    for x in b.get("enrollments", []):
        c.execute("INSERT OR IGNORE INTO enrollments(id,course_id,student_id,joined_at) VALUES(?,?,?,?)",
                  (x["id"], x["courseId"], x["studentId"], x.get("joinedAt", now_ms())))
    for x in b.get("lessons", []):
        c.execute("INSERT OR IGNORE INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded) VALUES(?,?,?,?,?,?,?,?)",
                  (x["id"], x["courseId"], x["studentId"], x["date"], x["time"],
                   x.get("duration", 60), x["topic"], 1 if x.get("reminded") else 0))
    for x in b.get("homeworks", []):
        c.execute("INSERT OR IGNORE INTO homeworks VALUES(?,?,?,?,?,?,?,'text','until_grade')",
                  (x["id"], x["courseId"], x["title"], x.get("desc", ""), x["due"],
                   x.get("studentId"), x.get("createdAt", now_ms())))
    for x in b.get("submissions", []):
        c.execute("INSERT OR IGNORE INTO submissions VALUES(?,?,?,?,?,?,?,?,0)",
                  (x["id"], x["hwId"], x["studentId"], x["text"],
                   x.get("submittedAt", now_ms()), x.get("grade"),
                   x.get("comment", ""), x.get("gradedAt")))
    for x in b.get("notifications", []):
        c.execute("INSERT OR IGNORE INTO notifications VALUES(?,?,?,?,?,?,?)",
                  (x["id"], x["userId"], x["text"], x.get("kind", "info"),
                   1 if x.get("read") else 0, x.get("createdAt", now_ms()),
                   json.dumps(x["link"]) if x.get("link") else None))
    return {"ok": True, "migrated": True}
