#!/usr/bin/env python3
"""Кафедра — бэкенд платформы для репетиторов.

Стандартная библиотека Python: http.server + sqlite3.
Запуск: python3 server.py [--port 8000] [--host 127.0.0.1]
База: kafedra.db рядом со скриптом.
"""
import argparse
import base64
import hashlib
import json
import re
import secrets
import sqlite3
import time
import os
from urllib.parse import quote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("KAFEDRA_DB") or os.path.join(ROOT, "kafedra.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  pass TEXT NOT NULL, role TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS courses(
  id TEXT PRIMARY KEY, tutor_id TEXT NOT NULL, title TEXT NOT NULL,
  subject TEXT NOT NULL, descr TEXT NOT NULL DEFAULT '', code TEXT UNIQUE NOT NULL,
  created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS enrollments(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  joined_at INTEGER NOT NULL, UNIQUE(course_id, student_id));
CREATE TABLE IF NOT EXISTS lessons(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  date TEXT NOT NULL, time TEXT NOT NULL, duration INTEGER NOT NULL,
  topic TEXT NOT NULL, reminded INTEGER NOT NULL DEFAULT 0,
  series_id TEXT, series_idx INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS homeworks(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, title TEXT NOT NULL,
  descr TEXT NOT NULL, due TEXT NOT NULL, student_id TEXT,
  created_at INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'text',
  allow_edit TEXT NOT NULL DEFAULT 'until_grade');
CREATE TABLE IF NOT EXISTS questions(
  id TEXT PRIMARY KEY, hw_id TEXT NOT NULL, idx INTEGER NOT NULL, text TEXT NOT NULL,
  qtype TEXT NOT NULL DEFAULT 'input', correct TEXT NOT NULL DEFAULT '',
  options TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS files(
  id TEXT PRIMARY KEY, owner_type TEXT NOT NULL, owner_id TEXT NOT NULL,
  name TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
  data BLOB NOT NULL, uploader_id TEXT NOT NULL, uploaded_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS submissions(
  id TEXT PRIMARY KEY, hw_id TEXT NOT NULL, student_id TEXT NOT NULL,
  text TEXT NOT NULL, submitted_at INTEGER NOT NULL, grade INTEGER,
  comment TEXT NOT NULL DEFAULT '', graded_at INTEGER, edits INTEGER NOT NULL DEFAULT 0,
  UNIQUE(hw_id, student_id));
CREATE TABLE IF NOT EXISTS submission_versions(
  id TEXT PRIMARY KEY, sub_id TEXT NOT NULL, idx INTEGER NOT NULL,
  text TEXT NOT NULL, created_at INTEGER NOT NULL, grade INTEGER,
  comment TEXT NOT NULL DEFAULT '', files TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS notifications(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, text TEXT NOT NULL, kind TEXT NOT NULL,
  read INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, link TEXT);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at INTEGER NOT NULL);
"""


def conn():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


def now_ms():
    return int(time.time() * 1000)


def uid():
    return secrets.token_hex(5) + format(now_ms(), "x")[-4:]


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


def notify(c, user_id, text, kind="info", link=None):
    if not user_id:
        return
    c.execute("INSERT INTO notifications VALUES(?,?,?,?,?,?,?)",
              (uid(), user_id, text, kind, 0, now_ms(), json.dumps(link) if link else None))


def pub_user(r):
    return {"id": r["id"], "name": r["name"], "email": r["email"], "role": r["role"], "createdAt": r["created_at"]}


MAX_FILES = 5
MAX_FILE_SIZE = 10 * 1024 * 1024


def file_meta(c, owner_type, owner_id):
    return [{"id": r["id"], "name": r["name"], "size": r["size"], "mime": r["mime"]}
            for r in c.execute("SELECT id,name,size,mime FROM files WHERE owner_type=? AND owner_id=? ORDER BY uploaded_at", (owner_type, owner_id))]


def save_files(c, owner_type, owner_id, uploader, items):
    items = items or []
    existing = c.execute("SELECT COUNT(*) FROM files WHERE owner_type=? AND owner_id=?", (owner_type, owner_id)).fetchone()[0]
    if existing + len(items) > MAX_FILES:
        raise ApiError(f"Не больше {MAX_FILES} файлов")
    for it in items:
        name = os.path.basename(str(it.get("name") or "file"))[:120]
        try:
            data = base64.b64decode(str(it.get("data") or ""), validate=True)
        except Exception:
            raise ApiError(f"Некорректные данные файла «{name}»")
        if not data:
            raise ApiError(f"Пустой файл «{name}»")
        if len(data) > MAX_FILE_SIZE:
            raise ApiError(f"Файл «{name}» больше 10 МБ")
        c.execute("INSERT INTO files VALUES(?,?,?,?,?,?,?,?,?)",
                  (uid(), owner_type, owner_id, name, str(it.get("mime") or "application/octet-stream"),
                   len(data), data, uploader, now_ms()))


def sub_versions(c, sub):
    rows = c.execute("SELECT * FROM submission_versions WHERE sub_id=? ORDER BY idx", (sub["id"],)).fetchall()
    if rows:
        return [{"idx": r["idx"], "text": r["text"], "createdAt": r["created_at"], "grade": r["grade"],
                 "comment": r["comment"], "files": json.loads(r["files"])} for r in rows]
    return [{"idx": 1, "text": sub["text"], "createdAt": sub["submitted_at"], "grade": sub["grade"],
             "comment": sub["comment"], "files": [f["name"] for f in file_meta(c, "submission", sub["id"])]}]


def ensure_baseline_version(c, sub):
    if c.execute("SELECT 1 FROM submission_versions WHERE sub_id=?", (sub["id"],)).fetchone():
        return
    names = [f["name"] for f in file_meta(c, "submission", sub["id"])]
    c.execute("INSERT INTO submission_versions VALUES(?,?,?,?,?,?,?,?)",
              (uid(), sub["id"], 1, sub["text"], sub["submitted_at"], sub["grade"], sub["comment"], json.dumps(names, ensure_ascii=False)))


def fmt_dt(date_s, time_s):
    import datetime
    d = datetime.date.fromisoformat(date_s)
    months = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
    return f"{d.day} {months[d.month - 1]} в {time_s}"


def run_reminders(c):
    import datetime
    now = datetime.datetime.now()
    rows = c.execute("SELECT * FROM lessons WHERE reminded=0").fetchall()
    for l in rows:
        try:
            t = datetime.datetime.fromisoformat(f"{l['date']}T{l['time']}:00")
        except ValueError:
            continue
        delta = (t - now).total_seconds()
        if 0 < delta <= 86400:
            c.execute("UPDATE lessons SET reminded=1 WHERE id=?", (l["id"],))
            course = c.execute("SELECT * FROM courses WHERE id=?", (l["course_id"],)).fetchone()
            if not course:
                continue
            student = c.execute("SELECT * FROM users WHERE id=?", (l["student_id"],)).fetchone()
            when = fmt_dt(l["date"], l["time"])
            link = {"courseId": course["id"], "tab": "schedule"}
            notify(c, l["student_id"], f"Напоминание: занятие «{l['topic']}» по курсу «{course['title']}» — {when}.", "lesson", link)
            notify(c, course["tutor_id"], f"Скоро занятие с учеником {student['name'] if student else ''}: «{l['topic']}», {when}.", "lesson", link)


def state(c, user):
    run_reminders(c)
    users = [pub_user(r) for r in c.execute("SELECT * FROM users")]
    courses = [{"id": r["id"], "tutorId": r["tutor_id"], "title": r["title"], "subject": r["subject"],
                "desc": r["descr"], "code": r["code"], "createdAt": r["created_at"]}
               for r in c.execute("SELECT * FROM courses")]
    enrollments = [{"id": r["id"], "courseId": r["course_id"], "studentId": r["student_id"], "joinedAt": r["joined_at"]}
                   for r in c.execute("SELECT * FROM enrollments")]
    lessons = [{"id": r["id"], "courseId": r["course_id"], "studentId": r["student_id"], "date": r["date"],
                "time": r["time"], "duration": r["duration"], "topic": r["topic"], "reminded": bool(r["reminded"]),
                "seriesId": r["series_id"], "seriesIdx": r["series_idx"]}
               for r in c.execute("SELECT * FROM lessons")]
    tutors = {r["id"]: r["tutor_id"] for r in c.execute("SELECT id,tutor_id FROM courses")}
    homeworks = []
    for r in c.execute("SELECT * FROM homeworks"):
        # правильные ответы видны репетитору и ученику только после сдачи работы
        may_see = tutors.get(r["course_id"]) == user["id"] or c.execute(
            "SELECT 1 FROM submissions WHERE hw_id=? AND student_id=?", (r["id"], user["id"])).fetchone()
        qs = []
        for q in c.execute("SELECT * FROM questions WHERE hw_id=? ORDER BY idx", (r["id"],)):
            qd = {"id": q["id"], "text": q["text"], "qtype": q["qtype"], "options": json.loads(q["options"]),
                  "files": file_meta(c, "question", q["id"])}
            if may_see:
                qd["correct"] = q["correct"]
            qs.append(qd)
        homeworks.append({"id": r["id"], "courseId": r["course_id"], "title": r["title"], "desc": r["descr"],
                          "due": r["due"], "studentId": r["student_id"], "createdAt": r["created_at"], "kind": r["kind"],
                          "allowEdit": r["allow_edit"], "questions": qs, "files": file_meta(c, "hw", r["id"])})
    submissions = [{"id": r["id"], "hwId": r["hw_id"], "studentId": r["student_id"], "text": r["text"],
                    "submittedAt": r["submitted_at"], "grade": r["grade"], "comment": r["comment"], "gradedAt": r["graded_at"],
                    "edits": r["edits"], "files": file_meta(c, "submission", r["id"]),
                    "versions": sub_versions(c, r)}
                   for r in c.execute("SELECT * FROM submissions")]
    notifications = [{"id": r["id"], "userId": r["user_id"], "text": r["text"], "kind": r["kind"],
                      "read": bool(r["read"]), "createdAt": r["created_at"],
                      "link": json.loads(r["link"]) if r["link"] else None}
                     for r in c.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100", (user["id"],))]
    return {"me": pub_user(user), "asset": int(os.path.getmtime(os.path.join(ROOT, "index.html")) * 1000),
            "db": {"users": users, "courses": courses, "enrollments": enrollments,
                   "lessons": lessons, "homeworks": homeworks, "submissions": submissions,
                   "notifications": notifications}}


def seed_demo(c):
    if c.execute("SELECT 1 FROM users WHERE email='demo@kafedra.ru'").fetchone():
        return
    import datetime
    tutor = uid()
    student = uid()
    t = now_ms()
    c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)", (tutor, "Анна Соколова", "demo@kafedra.ru", hash_pass("demo123"), "tutor", t))
    c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)", (student, "Иван Петров", "student@kafedra.ru", hash_pass("demo123"), "student", t))
    course = uid()
    c.execute("INSERT INTO courses VALUES(?,?,?,?,?,?,?)",
              (course, tutor, "Математика ЕГЭ · профиль", "Математика",
               "Подготовка к профильному ЕГЭ: разбор вариантов, тригонометрия, планиметрия, параметры.", "MATH24", t))
    c.execute("INSERT INTO enrollments VALUES(?,?,?,?)", (uid(), course, student, t - 6 * 86400000))
    day = lambda n: (datetime.date.today() + datetime.timedelta(days=n)).isoformat()
    for n, tm, topic in [(1, "17:00", "Тригонометрия: уравнения"), (4, "17:00", "Планиметрия: окружности"),
                         (8, "16:00", "Пробный вариант №12"), (-3, "17:00", "Стереометрия: сечения")]:
        c.execute("INSERT INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded) VALUES(?,?,?,?,?,?,?,0)",
                  (uid(), course, student, day(n), tm, 90, topic))
    hw1, hw2 = uid(), uid()
    c.execute("INSERT INTO homeworks VALUES(?,?,?,?,?,?,?,'text','until_grade')",
              (hw1, course, "Вариант №7: задания 1–12",
               "Решите задания 1–12 из варианта №7. Оформите решение письменно, ответы пришлите текстом. Особое внимание — заданию 12 (тригонометрическое уравнение).",
               f"{day(2)}T20:00", None, t - 2 * 86400000))
    c.execute("INSERT INTO homeworks VALUES(?,?,?,?,?,?,?,'text','until_grade')",
              (hw2, course, "Тригонометрия: 10 уравнений",
               "Решите 10 уравнений из подборки (файл в чате). Для каждого укажите корни, принадлежащие отрезку [−π; π/2].",
               f"{day(5)}T20:00", None, t - 86400000))
    c.execute("INSERT INTO submissions VALUES(?,?,?,?,?,NULL,'',NULL,0)",
              (uid(), hw1, student,
               "1) 0,5  2) 12  3) −4  4) 2,4  5) 90  6) 15  7) 3  8) 0,8  9) 25  10) 6  11) 72  12) x = π/6 + 2πk; x = 5π/6 + 2πk, k ∈ Z. На отрезке [−π; π/2]: −7π/6 не входит; подходит π/6.",
               t - 3600000))
    notify(c, tutor, "Иван Петров сдал работу «Вариант №7: задания 1–12» — проверьте.", "submission", {"courseId": course, "tab": "hw"})
    notify(c, student, "Новое ДЗ по курсу «Математика ЕГЭ · профиль»: «Тригонометрия: 10 уравнений».", "hw", {"courseId": course, "tab": "hw"})


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


class Handler(BaseHTTPRequestHandler):
    server_version = "Kafedra/1.0"

    def log_message(self, fmt, *args):
        pass

    # ---------- helpers ----------
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 60_000_000:
            raise ApiError("Слишком большой запрос", 413)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            raise ApiError("Некорректный JSON")

    def _auth(self, c, token_override=None):
        h = self.headers.get("Authorization") or ""
        token = token_override or (h[7:] if h.startswith("Bearer ") else None)
        if not token:
            raise ApiError("Требуется вход", 401)
        row = c.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (token,)).fetchone()
        if not row:
            raise ApiError("Сессия истекла — войдите снова", 401)
        return row

    def _course(self, c, cid, user=None, tutor_only=False):
        course = c.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
        if not course:
            raise ApiError("Курс не найден", 404)
        if tutor_only and course["tutor_id"] != user["id"]:
            raise ApiError("Это курс другого репетитора", 403)
        return course

    def _enrolled(self, c, cid, sid):
        return c.execute("SELECT 1 FROM enrollments WHERE course_id=? AND student_id=?", (cid, sid)).fetchone()

    # ---------- routing ----------
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            with open(os.path.join(ROOT, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if path == "/api/state":
            try:
                with conn() as c:
                    user = self._auth(c)
                    return self._send(200, state(c, user))
            except ApiError as e:
                return self._send(e.code, {"error": str(e)})
        m = re.fullmatch(r"/api/files/([\w-]+)", path)
        if m:
            try:
                qs = parse_qs(urlparse(self.path).query)
                with conn() as c:
                    user = self._auth(c, (qs.get("token") or [None])[0])
                    f = c.execute("SELECT * FROM files WHERE id=?", (m.group(1),)).fetchone()
                    if not f:
                        raise ApiError("Файл не найден", 404)
                    if f["owner_type"] == "hw":
                        hw = c.execute("SELECT * FROM homeworks WHERE id=?", (f["owner_id"],)).fetchone()
                        course = self._course(c, hw["course_id"]) if hw else None
                        allowed = course and (course["tutor_id"] == user["id"] or self._enrolled(c, course["id"], user["id"]))
                    elif f["owner_type"] == "question":
                        q = c.execute("SELECT * FROM questions WHERE id=?", (f["owner_id"],)).fetchone()
                        hw = c.execute("SELECT * FROM homeworks WHERE id=?", (q["hw_id"],)).fetchone() if q else None
                        course = self._course(c, hw["course_id"]) if hw else None
                        allowed = course and (course["tutor_id"] == user["id"] or self._enrolled(c, course["id"], user["id"]))
                    else:
                        sub = c.execute("SELECT * FROM submissions WHERE id=?", (f["owner_id"],)).fetchone()
                        hw = c.execute("SELECT * FROM homeworks WHERE id=?", (sub["hw_id"],)).fetchone() if sub else None
                        course = self._course(c, hw["course_id"]) if hw else None
                        allowed = sub and (sub["student_id"] == user["id"] or (course and course["tutor_id"] == user["id"]))
                    if not allowed:
                        raise ApiError("Нет доступа к файлу", 403)
                    self.send_response(200)
                    self.send_header("Content-Type", f["mime"])
                    self.send_header("Content-Length", str(f["size"]))
                    self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(f["name"]))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(f["data"])
                    return
            except ApiError as e:
                return self._send(e.code, {"error": str(e)})
            except (BrokenPipeError, ConnectionResetError):
                return
        return self._send(404, {"error": "Не найдено"})

    def do_DELETE(self):
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/lessons/([\w-]+)", path)
        if m:
            with conn() as c:
                user = self._auth(c)
                l = c.execute("SELECT * FROM lessons WHERE id=?", (m.group(1),)).fetchone()
                if not l:
                    raise ApiError("Занятие не найдено", 404)
                course = self._course(c, l["course_id"], user, tutor_only=True)
                c.execute("DELETE FROM lessons WHERE id=?", (l["id"],))
                notify(c, l["student_id"],
                       f"Занятие «{l['topic']}» ({fmt_dt(l['date'], l['time'])}) по курсу «{course['title']}» отменено.",
                       "lesson", {"courseId": course["id"], "tab": "schedule"})
                c.commit()
                return self._send(200, {"ok": True})
        return self._send(404, {"error": "Не найдено"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self._body()
            with conn() as c:
                result = self.route(c, path, body)
                c.commit()
                return self._send(200, result)
        except ApiError as e:
            return self._send(e.code, {"error": str(e)})
        except sqlite3.IntegrityError:
            return self._send(400, {"error": "Конфликт данных (возможно, уже существует)"})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            return self._send(500, {"error": f"Внутренняя ошибка: {e}"})

    def route(self, c, path, b):
        if path == "/api/register":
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
            c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)", (uid_, name, email, hash_pass(pw), role, now_ms()))
            notify(c, uid_, "Добро пожаловать! Создайте первый курс и поделитесь кодом с учениками." if role == "tutor"
                   else "Добро пожаловать! Подключитесь к курсу по коду от репетитора.")
            return self._session(c, uid_)

        if path == "/api/login":
            email = str(b.get("email") or "").strip().lower()
            row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not row or not check_pass(str(b.get("pass") or ""), row["pass"]):
                raise ApiError("Неверный email или пароль", 401)
            if row["pass"].startswith("legacy:"):
                c.execute("UPDATE users SET pass=? WHERE id=?", (hash_pass(str(b.get("pass"))), row["id"]))
            return self._session(c, row["id"])

        if path == "/api/logout":
            h = self.headers.get("Authorization") or ""
            c.execute("DELETE FROM sessions WHERE token=?", (h[7:],))
            return {"ok": True}

        if path == "/api/demo":
            seed_demo(c)
            email = "demo@kafedra.ru" if b.get("role") == "tutor" else "student@kafedra.ru"
            row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            return self._session(c, row["id"])

        if path == "/api/migrate":
            if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                return {"ok": True, "skipped": True}
            for u in b.get("users", []):
                c.execute("INSERT OR IGNORE INTO users VALUES(?,?,?,?,?,?)",
                          (u["id"], u["name"], u["email"], "legacy:" + u["pass"], u["role"], u.get("createdAt", now_ms())))
            for x in b.get("courses", []):
                c.execute("INSERT OR IGNORE INTO courses VALUES(?,?,?,?,?,?,?)",
                          (x["id"], x["tutorId"], x["title"], x["subject"], x.get("desc", ""), x["code"], x.get("createdAt", now_ms())))
            for x in b.get("enrollments", []):
                c.execute("INSERT OR IGNORE INTO enrollments VALUES(?,?,?,?)", (x["id"], x["courseId"], x["studentId"], x.get("joinedAt", now_ms())))
            for x in b.get("lessons", []):
                c.execute("INSERT OR IGNORE INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded) VALUES(?,?,?,?,?,?,?,?)",
                          (x["id"], x["courseId"], x["studentId"], x["date"], x["time"], x.get("duration", 60), x["topic"], 1 if x.get("reminded") else 0))
            for x in b.get("homeworks", []):
                c.execute("INSERT OR IGNORE INTO homeworks VALUES(?,?,?,?,?,?,?,'text','until_grade')",
                          (x["id"], x["courseId"], x["title"], x.get("desc", ""), x["due"], x.get("studentId"), x.get("createdAt", now_ms())))
            for x in b.get("submissions", []):
                c.execute("INSERT OR IGNORE INTO submissions VALUES(?,?,?,?,?,?,?,?,0)",
                          (x["id"], x["hwId"], x["studentId"], x["text"], x.get("submittedAt", now_ms()), x.get("grade"), x.get("comment", ""), x.get("gradedAt")))
            for x in b.get("notifications", []):
                c.execute("INSERT OR IGNORE INTO notifications VALUES(?,?,?,?,?,?,?)",
                          (x["id"], x["userId"], x["text"], x.get("kind", "info"), 1 if x.get("read") else 0,
                           x.get("createdAt", now_ms()), json.dumps(x["link"]) if x.get("link") else None))
            return {"ok": True, "migrated": True}

        user = self._auth(c)

        if path == "/api/courses":
            if user["role"] != "tutor":
                raise ApiError("Создавать курсы могут только репетиторы", 403)
            title = str(b.get("title") or "").strip()
            if not title:
                raise ApiError("Укажите название курса")
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
            while True:
                code = "".join(secrets.choice(alphabet) for _ in range(6))
                if not c.execute("SELECT 1 FROM courses WHERE code=?", (code,)).fetchone():
                    break
            cid = uid()
            c.execute("INSERT INTO courses VALUES(?,?,?,?,?,?,?)",
                      (cid, user["id"], title, str(b.get("subject") or "Другое"), str(b.get("desc") or ""), code, now_ms()))
            return {"ok": True, "courseId": cid, "code": code}

        if path == "/api/join":
            if user["role"] != "student":
                raise ApiError("Подключаться к курсам могут только ученики", 403)
            code = str(b.get("code") or "").strip().upper()
            course = c.execute("SELECT * FROM courses WHERE code=?", (code,)).fetchone()
            if not course:
                raise ApiError("Курс с таким кодом не найден")
            if self._enrolled(c, course["id"], user["id"]):
                raise ApiError("Вы уже подключены к этому курсу")
            c.execute("INSERT INTO enrollments VALUES(?,?,?,?)", (uid(), course["id"], user["id"], now_ms()))
            notify(c, course["tutor_id"], f"{user['name']} подключился к курсу «{course['title']}».", "student", {"courseId": course["id"], "tab": "students"})
            tutor = c.execute("SELECT * FROM users WHERE id=?", (course["tutor_id"],)).fetchone()
            notify(c, user["id"], f"Вы подключены к курсу «{course['title']}». Репетитор: {tutor['name'] if tutor else ''}.", "info", {"courseId": course["id"], "tab": "schedule"})
            return {"ok": True, "courseId": course["id"]}

        if path == "/api/lessons/edit":
            l = c.execute("SELECT * FROM lessons WHERE id=?", (str(b.get("id") or ""),)).fetchone()
            if not l:
                raise ApiError("Занятие не найдено", 404)
            course = self._course(c, l["course_id"], user, tutor_only=True)
            date, tm = str(b.get("date") or ""), str(b.get("time") or "")
            topic = str(b.get("topic") or "").strip()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or not re.fullmatch(r"\d{2}:\d{2}", tm) or not topic:
                raise ApiError("Укажите дату, время и тему занятия")
            import datetime
            dur = int(b.get("duration") or l["duration"])
            targets = [l]
            if b.get("scope") == "chain" and l["series_id"]:
                targets = c.execute("SELECT * FROM lessons WHERE series_id=? AND series_idx>=? ORDER BY series_idx",
                                    (l["series_id"], l["series_idx"])).fetchall()
            delta = (datetime.datetime.fromisoformat(f"{date}T{tm}")
                     - datetime.datetime.fromisoformat(f"{l['date']}T{l['time']}"))
            for r in targets:
                nd = datetime.datetime.fromisoformat(f"{r['date']}T{r['time']}") + delta
                c.execute("UPDATE lessons SET date=?, time=?, duration=?, topic=?, reminded=0 WHERE id=?",
                          (nd.date().isoformat(), nd.strftime("%H:%M"), dur, topic, r["id"]))
            link = {"courseId": course["id"], "tab": "schedule"}
            if len(targets) == 1:
                notify(c, l["student_id"], f"Занятие по курсу «{course['title']}» перенесено: «{topic}» — {fmt_dt(date, tm)}.", "lesson", link)
            else:
                notify(c, l["student_id"], f"Серия занятий по курсу «{course['title']}» изменена: {len(targets)} шт. начиная с {fmt_dt(date, tm)}.", "lesson", link)
            return {"ok": True, "count": len(targets)}

        if path == "/api/lessons":
            course = self._course(c, b.get("courseId"), user, tutor_only=True)
            sid = b.get("studentId")
            if not self._enrolled(c, course["id"], sid):
                raise ApiError("Ученик не подключён к курсу")
            date, tm, topic = str(b.get("date") or ""), str(b.get("time") or ""), str(b.get("topic") or "").strip()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or not re.fullmatch(r"\d{2}:\d{2}", tm):
                raise ApiError("Укажите дату и время занятия")
            import datetime
            d0 = datetime.date.fromisoformat(date)
            series = b.get("series") or {}
            count = int(series.get("count") or 1)
            until = series.get("until") or None
            topics = [str(t).strip()[:100] for t in (series.get("topics") or []) if str(t).strip()]
            if not topic and not topics:
                raise ApiError("Укажите тему занятия или список тем серии")
            if not topic:
                topic = topics[0]
            slots = {}
            for it in (series.get("weekdays") or []):
                wd, wtm = it.get("weekday"), str(it.get("time") or "")
                if not isinstance(wd, int) or not 0 <= wd <= 6 or not re.fullmatch(r"\d{2}:\d{2}", wtm):
                    raise ApiError("Некорректный день недели или время")
                slots[wd] = wtm
            if series and not slots:
                raise ApiError("Выберите хотя бы один день недели")
            if not 1 <= count <= 60:
                raise ApiError("Число занятий в серии — от 1 до 60")
            if until and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
                raise ApiError("Некорректная дата окончания серии")
            made = []
            series_id = uid() if slots else None
            d = d0
            for _ in range(732):
                if len(made) >= (count if slots else 1):
                    break
                if until and d.isoformat() > until:
                    break
                if not slots or d.weekday() in slots:
                    t = slots[d.weekday()] if slots else tm
                    tp = topics[len(made) % len(topics)] if topics else topic
                    lid = uid()
                    c.execute("INSERT INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded,series_id,series_idx) VALUES(?,?,?,?,?,?,?,0,?,?)",
                              (lid, course["id"], sid, d.isoformat(), t, int(b.get("duration") or 60), tp, series_id, len(made)))
                    made.append((lid, d.isoformat(), t, tp))
                d += datetime.timedelta(days=1)
            if not made:
                raise ApiError("Серия не содержит занятий — проверьте дни недели и дату окончания")
            link = {"courseId": course["id"], "tab": "schedule"}
            if len(made) == 1:
                notify(c, sid, f"Назначено занятие по курсу «{course['title']}»: «{made[0][3]}» — {fmt_dt(made[0][1], made[0][2])}.", "lesson", link)
            else:
                notify(c, sid, f"Назначена серия из {len(made)} занятий по курсу «{course['title']}» с {fmt_dt(made[0][1], made[0][2])}.", "lesson", link)
            return {"ok": True, "id": made[0][0], "count": len(made)}

        if path == "/api/remove-student":
            course = self._course(c, b.get("courseId"), user, tutor_only=True)
            sid = b.get("studentId")
            c.execute("DELETE FROM enrollments WHERE course_id=? AND student_id=?", (course["id"], sid))
            c.execute("DELETE FROM lessons WHERE course_id=? AND student_id=?", (course["id"], sid))
            c.execute("DELETE FROM submission_versions WHERE sub_id IN (SELECT id FROM submissions WHERE student_id=? AND hw_id IN (SELECT id FROM homeworks WHERE course_id=?))", (sid, course["id"]))
            c.execute("DELETE FROM submissions WHERE student_id=? AND hw_id IN (SELECT id FROM homeworks WHERE course_id=?)", (sid, course["id"]))
            notify(c, sid, f"Вы отключены от курса «{course['title']}».", "info")
            return {"ok": True}

        if path == "/api/homeworks":
            course = self._course(c, b.get("courseId"), user, tutor_only=True)
            title, desc, due = str(b.get("title") or "").strip(), str(b.get("desc") or "").strip(), str(b.get("due") or "")
            kind = b.get("kind") if b.get("kind") in ("text", "test") else "text"
            questions = []
            for item in b.get("questions") or []:
                if isinstance(item, str):
                    item = {"text": item}
                text = str(item.get("text") or "").strip()
                if not text:
                    continue
                qtype = item.get("qtype") if item.get("qtype") in ("input", "choice") else "input"
                options = [str(o).strip()[:300] for o in (item.get("options") or []) if str(o).strip()]
                correct = str(item.get("correct") or "").strip()[:500]
                if qtype == "choice":
                    if len(options) < 2:
                        raise ApiError(f"У вопроса «{text[:40]}» нужно минимум 2 варианта")
                    if correct not in options:
                        raise ApiError(f"Отметьте правильный вариант у вопроса «{text[:40]}»")
                questions.append({"text": text[:500], "qtype": qtype, "options": options, "correct": correct,
                                  "files": item.get("files") or []})
            if not title or not due or (kind == "text" and not desc):
                raise ApiError("Заполните название, задание и дедлайн")
            if kind == "test" and not questions:
                raise ApiError("Добавьте хотя бы один вопрос")
            if len(questions) > 30:
                raise ApiError("Не больше 30 вопросов")
            sid = b.get("studentId") or None
            if sid and not self._enrolled(c, course["id"], sid):
                raise ApiError("Ученик не подключён к курсу")
            hid = uid()
            allow_edit = b.get("allowEdit") if b.get("allowEdit") in ("until_grade", "never", "always") else "until_grade"
            c.execute("INSERT INTO homeworks VALUES(?,?,?,?,?,?,?,?,?)", (hid, course["id"], title, desc, due, sid, now_ms(), kind, allow_edit))
            for i, q in enumerate(questions):
                qid = uid()
                c.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?)",
                          (qid, hid, i, q["text"], q["qtype"], q["correct"], json.dumps(q["options"], ensure_ascii=False)))
                qfiles = q.get("files") or []
                if len(qfiles) > 3:
                    raise ApiError("Не больше 3 файлов на вопрос")
                save_files(c, "question", qid, user["id"], qfiles)
            save_files(c, "hw", hid, user["id"], b.get("files"))
            nfiles = c.execute("SELECT COUNT(*) FROM files WHERE owner_type='hw' AND owner_id=?", (hid,)).fetchone()[0]
            targets = [sid] if sid else [r["student_id"] for r in c.execute("SELECT student_id FROM enrollments WHERE course_id=?", (course["id"],))]
            label = "Тест" if kind == "test" else "Новое ДЗ"
            for t in targets:
                notify(c, t, f"{label} по курсу «{course['title']}»: «{title}». Дедлайн {due.replace('T', ' ')}." + (f" Файлов: {nfiles}." if nfiles else ""), "hw", {"courseId": course["id"], "tab": "hw", "hwId": hid})
            return {"ok": True, "id": hid}

        if path == "/api/submissions":
            hw = c.execute("SELECT * FROM homeworks WHERE id=?", (b.get("hwId"),)).fetchone()
            if not hw:
                raise ApiError("Задание не найдено", 404)
            course = self._course(c, hw["course_id"])
            if not self._enrolled(c, course["id"], user["id"]):
                raise ApiError("Вы не подключены к курсу", 403)
            if hw["student_id"] and hw["student_id"] != user["id"]:
                raise ApiError("Это задание выдано другому ученику", 403)
            text = str(b.get("text") or "").strip()
            if hw["kind"] == "test":
                try:
                    answers = json.loads(text)
                    assert isinstance(answers, dict)
                except Exception:
                    raise ApiError("Некорректные ответы теста")
                qs = c.execute("SELECT id FROM questions WHERE hw_id=? ORDER BY idx", (hw["id"],)).fetchall()
                clean = {}
                for q in qs:
                    val = str(answers.get(q["id"]) or "").strip()
                    if not val:
                        raise ApiError("Ответьте на все вопросы теста")
                    clean[q["id"]] = val[:2000]
                text = json.dumps(clean, ensure_ascii=False)
            elif not text:
                raise ApiError("Напишите ответ")
            sub = c.execute("SELECT * FROM submissions WHERE hw_id=? AND student_id=?", (hw["id"], user["id"])).fetchone()
            if sub:
                ensure_baseline_version(c, sub)
            regrade = False
            if sub:
                if hw["allow_edit"] == "never":
                    raise ApiError("Репетитор запретил изменять ответ по этому заданию")
                if sub["grade"] is not None:
                    if hw["allow_edit"] != "always":
                        raise ApiError("Работа уже оценена — изменить нельзя")
                    regrade = True
                if regrade:
                    c.execute("UPDATE submissions SET text=?, submitted_at=?, edits=edits+1, grade=NULL, comment='', graded_at=NULL WHERE id=?",
                              (text, now_ms(), sub["id"]))
                else:
                    c.execute("UPDATE submissions SET text=?, submitted_at=?, edits=edits+1 WHERE id=?", (text, now_ms(), sub["id"]))
                sub_id = sub["id"]
            else:
                sub_id = uid()
                c.execute("INSERT INTO submissions VALUES(?,?,?,?,?,NULL,'',NULL,0)", (sub_id, hw["id"], user["id"], text, now_ms()))
            for fid in b.get("removeFileIds") or []:
                c.execute("DELETE FROM files WHERE id=? AND owner_type='submission' AND owner_id=? AND uploader_id=?", (fid, sub_id, user["id"]))
            save_files(c, "submission", sub_id, user["id"], b.get("addFiles"))
            names = [f["name"] for f in file_meta(c, "submission", sub_id)]
            vidx = (c.execute("SELECT COALESCE(MAX(idx),0) FROM submission_versions WHERE sub_id=?", (sub_id,)).fetchone()[0]) + 1
            c.execute("INSERT INTO submission_versions VALUES(?,?,?,?,?,?,?,?)",
                      (uid(), sub_id, vidx, text, now_ms(), None, "", json.dumps(names, ensure_ascii=False)))
            nfiles = c.execute("SELECT COUNT(*) FROM files WHERE owner_type='submission' AND owner_id=?", (sub_id,)).fetchone()[0]
            files_note = f" Файлов: {nfiles}." if nfiles else ""
            if sub and regrade:
                notify(c, course["tutor_id"], f"{user['name']} изменил ответ по «{hw['title']}» после оценки — оценка сброшена, проверьте повторно." + files_note, "submission", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
            elif sub:
                notify(c, course["tutor_id"], f"{user['name']} изменил работу «{hw['title']}» — проверьте обновлённый ответ." + files_note, "submission", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
            else:
                notify(c, course["tutor_id"], f"{user['name']} сдал работу «{hw['title']}» — проверьте." + files_note, "submission", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
            return {"ok": True}

        if path == "/api/grade":
            sub = c.execute("SELECT * FROM submissions WHERE id=?", (b.get("subId"),)).fetchone()
            if not sub:
                raise ApiError("Ответ не найден", 404)
            hw = c.execute("SELECT * FROM homeworks WHERE id=?", (sub["hw_id"],)).fetchone()
            course = self._course(c, hw["course_id"], user, tutor_only=True)
            grade = int(b.get("grade"))
            if grade not in (2, 3, 4, 5):
                raise ApiError("Оценка от 2 до 5")
            comment = str(b.get("comment") or "").strip()
            c.execute("UPDATE submissions SET grade=?, comment=?, graded_at=? WHERE id=?", (grade, comment, now_ms(), sub["id"]))
            c.execute("UPDATE submission_versions SET grade=?, comment=? WHERE sub_id=? AND idx=(SELECT MAX(idx) FROM submission_versions WHERE sub_id=?)",
                      (grade, comment, sub["id"], sub["id"]))
            notify(c, sub["student_id"],
                   f"Работа «{hw['title']}» проверена: оценка {grade}/5." + (f" Комментарий: «{comment}»" if comment else ""),
                   "grade", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
            return {"ok": True}

        if path == "/api/notifications/read":
            if b.get("all"):
                c.execute("UPDATE notifications SET read=1 WHERE user_id=?", (user["id"],))
            else:
                c.execute("UPDATE notifications SET read=1 WHERE id=? AND user_id=?", (b.get("id"), user["id"]))
            return {"ok": True}

        raise ApiError("Неизвестный метод API", 404)

    def _session(self, c, user_id):
        token = secrets.token_hex(24)
        c.execute("INSERT INTO sessions VALUES(?,?,?)", (token, user_id, now_ms()))
        return {"token": token}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    with conn() as c:
        c.executescript(SCHEMA)
        cols = [r[1] for r in c.execute("PRAGMA table_info(homeworks)")]
        if "kind" not in cols:
            c.execute("ALTER TABLE homeworks ADD COLUMN kind TEXT NOT NULL DEFAULT 'text'")
        qcols = [r[1] for r in c.execute("PRAGMA table_info(questions)")]
        for col, ddl in [("qtype", "TEXT NOT NULL DEFAULT 'input'"), ("correct", "TEXT NOT NULL DEFAULT ''"), ("options", "TEXT NOT NULL DEFAULT '[]'")]:
            if col not in qcols:
                c.execute(f"ALTER TABLE questions ADD COLUMN {col} {ddl}")
        hcols = [r[1] for r in c.execute("PRAGMA table_info(homeworks)")]
        if "allow_edit" not in hcols:
            c.execute("ALTER TABLE homeworks ADD COLUMN allow_edit TEXT NOT NULL DEFAULT 'until_grade'")
        scols = [r[1] for r in c.execute("PRAGMA table_info(submissions)")]
        if "edits" not in scols:
            c.execute("ALTER TABLE submissions ADD COLUMN edits INTEGER NOT NULL DEFAULT 0")
        lcols = [r[1] for r in c.execute("PRAGMA table_info(lessons)")]
        if "series_id" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN series_id TEXT")
        if "series_idx" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN series_idx INTEGER NOT NULL DEFAULT 0")
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Кафедра: http://{args.host}:{args.port} (база: {DB_PATH})")
    srv.serve_forever()


if __name__ == "__main__":
    main()