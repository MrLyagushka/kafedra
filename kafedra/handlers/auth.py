"""Регистрация, вход, выход, демо-вход и legacy-миграция."""
import json
import re

from ..auth import check_pass, hash_pass, needs_rehash, new_session
from ..helpers import ApiError, gen_invite_code, notify, now_ms, pub_user, uid
from ..reminders import HOURS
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
    c.execute("INSERT INTO users(id,name,email,pass,role,created_at,tutor_code,tg_code) VALUES(?,?,?,?,?,?,?,?)",
              (uid_, name, email, hash_pass(pw), role, now_ms(),
               gen_invite_code(c) if role == "tutor" else None,
               gen_invite_code(c)))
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


def profile(ctx):
    """Личные данные: имя, email, смена пароля (с подтверждением текущего).

    Все поля необязательные, но нужно хотя бы одно. Роль не меняется:
    передача role, отличной от текущей, — ошибка. Сессия остаётся валидной.
    """
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if "role" in b and b.get("role") != user["role"]:
        raise ApiError("Роль изменить нельзя")
    name = str(b.get("name") or "").strip() if "name" in b else None
    email = str(b.get("email") or "").strip().lower() if "email" in b else None
    new_pw = str(b.get("newPassword") or "")
    if name is None and email is None and not new_pw:
        raise ApiError("Нет данных для изменения")
    if name is not None and len(name) < 2:
        raise ApiError("Укажите имя и фамилию")
    if email is not None:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ApiError("Некорректный email")
        if c.execute("SELECT 1 FROM users WHERE lower(email)=? AND id<>?",
                     (email, user["id"])).fetchone():
            raise ApiError("Этот email уже занят другим пользователем")
    if new_pw:
        if not check_pass(str(b.get("currentPassword") or ""), user["pass"]):
            raise ApiError("Текущий пароль указан неверно")
        if len(new_pw) < 6:
            raise ApiError("Пароль — минимум 6 символов")
    sets, vals = [], []
    if name is not None:
        sets.append("name=?"); vals.append(name)
    if email is not None:
        sets.append("email=?"); vals.append(email)
    if new_pw:
        sets.append("pass=?"); vals.append(hash_pass(new_pw))
    vals.append(user["id"])
    c.execute(f"UPDATE users SET {', '.join(sets)} WHERE id=?", vals)
    row = c.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    return {"ok": True, "user": pub_user(row)}


def reminders(ctx):
    """Пороги напоминаний о занятиях: hours — подмножество [24, 3, 1]."""
    user = ctx.auth()
    raw = ctx.body.get("hours")
    if not isinstance(raw, list) or any(type(h) is not int or h not in HOURS for h in raw):
        raise ApiError("Некорректные настройки напоминаний")
    hours = [h for h in HOURS if h in raw]
    ctx.c.execute("UPDATE users SET remind_hours=? WHERE id=?",
                  (",".join(map(str, hours)), user["id"]))
    return {"ok": True, "hours": hours}


def tg_code_regen(ctx):
    """Новый личный код для Telegram (ученик или репетитор): старый
    перестаёт работать, уже привязанные чаты остаются."""
    c = ctx.c
    user = ctx.auth()
    code = gen_invite_code(c)
    c.execute("UPDATE users SET tg_code=? WHERE id=?", (code, user["id"]))
    return {"ok": True, "tgCode": code}


def tg_unlink(ctx):
    """Отключение привязанного Telegram-чата (только своего)."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    row = c.execute("SELECT * FROM tg_links WHERE id=? AND student_id=?",
                    (b.get("linkId"), user["id"])).fetchone()
    if not row:
        raise ApiError("Привязка не найдена", 404)
    c.execute("DELETE FROM tg_links WHERE id=?", (row["id"],))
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
        c.execute("INSERT OR IGNORE INTO users(id,name,email,pass,role,created_at,tutor_code) VALUES(?,?,?,?,?,?,?)",
                  (u["id"], u["name"], u["email"], "legacy:" + u["pass"], u["role"],
                   u.get("createdAt", now_ms()),
                   gen_invite_code(c) if u["role"] == "tutor" else None))
    for x in b.get("courses", []):
        c.execute("INSERT OR IGNORE INTO courses(id,tutor_id,title,subject,descr,code,created_at) VALUES(?,?,?,?,?,?,?)",
                  (x["id"], x["tutorId"], x["title"], x["subject"], x.get("desc", ""),
                   x["code"], x.get("createdAt", now_ms())))
    for x in b.get("enrollments", []):
        c.execute("INSERT OR IGNORE INTO enrollments(id,course_id,student_id,joined_at) VALUES(?,?,?,?)",
                  (x["id"], x["courseId"], x["studentId"], x.get("joinedAt", now_ms())))
    for x in b.get("lessons", []):
        c.execute("INSERT OR IGNORE INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded) VALUES(?,?,?,?,?,?,?,?)",
                  (x["id"], x["courseId"], x["studentId"], x["date"], x["time"],
                   x.get("duration", 60), x["topic"], 1 if x.get("reminded") else 0))
    c.execute("INSERT OR IGNORE INTO lesson_students(lesson_id,student_id) SELECT id, student_id FROM lessons")
    for x in b.get("homeworks", []):
        c.execute("INSERT OR IGNORE INTO homeworks(id,course_id,title,descr,due,student_id,created_at,kind,allow_edit)"
                  " VALUES(?,?,?,?,?,?,?,'text','until_grade')",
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
