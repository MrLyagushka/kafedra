#!/usr/bin/env python3
"""HTTP-тесты API «Кафедры» — страховка для рефакторинга бэкенда.

Только stdlib (unittest + http.client). Тесты проверяют ПОВЕДЕНИЕ через HTTP:
server.py не импортируется, формат хешей паролей и устройство таблиц не проверяются
(исключение — legacy-хеш для /api/migrate, это часть контракта миграции).

Запуск (NixOS, python3 не в PATH):
    nix-shell -p python3 --run "python3 -m unittest discover -s tests -v"

Каждый TestCase-класс поднимает СВОЙ server.py на свободном порту с временной БД
(KAFEDRA_DB + --port/--host; сам server.py читает из env только KAFEDRA_DB,
порт/хост передаёт аргументами — как это делает kafedra.sh).

Известные баги текущего server.py (НЕ чинились, тесты написаны так, чтобы
проходить и до, и после исправления — подробности в отчёте):
  * do_DELETE не ловит ApiError: неавторизованный/чужой/несуществующий DELETE
    /api/lessons/<id> рвёт соединение без HTTP-ответа вместо 401/403/404.
  * /api/state раньше отдаёт ВСЕХ пользователей, курсы (с кодами), занятия, ДЗ
    и сдачи всех учеников любому авторизованному — ИСПРАВЛЕНО: state фильтруется
    по правам (см. tests/test_security.py).
  * /api/grade без grade или с нечисловым grade -> 500 вместо 400.
  * /api/lessons: дата/time, проходящие regex, но невалидные календарно
    («2026-02-30», «17:60») -> 500 вместо 400.
"""
import base64
import datetime
import sqlite3
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_PY = os.path.join(ROOT, "server.py")


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _http(port, method, path, body=None, token=None, raw=None, tolerant=False):
    """HTTP-запрос. Возвращает (status, data, headers).

    data — распарсенный JSON для application/json, иначе bytes.
    tolerant=True: обрыв соединения без ответа -> (None, None, {})
    (нужно для багованного do_DELETE, который рвёт соединение на ошибках).
    """
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if raw is not None:
        payload = raw
        headers["Content-Type"] = "application/json"
    elif body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    else:
        payload = None
    try:
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        status = resp.status
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        data = resp.read()
    except (http.client.HTTPException, OSError):
        if not tolerant:
            raise
        return None, None, {}
    finally:
        conn.close()
    if "json" in hdrs.get("content-type", ""):
        try:
            data = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            pass
    return status, data, hdrs


def _legacy_hash(pw):
    """Legacy-хеш браузерной версии (контракт /api/migrate): djb2 -> base36."""
    h = 5381
    for ch in pw:
        h = ((h << 5) + h + ord(ch)) & 0xFFFFFFFF
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    s = ""
    n = h
    while n:
        s = digits[n % 36] + s
        n //= 36
    return "h" + s


def _b64(data):
    return base64.b64encode(data).decode("ascii")


def _future_date(days=10):
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


def _next_weekday(weekday, min_days_ahead=7):
    d0 = datetime.date.today() + datetime.timedelta(days=min_days_ahead)
    return d0 + datetime.timedelta(days=(weekday - d0.weekday()) % 7)


class ApiTestCase(unittest.TestCase):
    """Базовый класс: свой сервер на свободном порту + временная БД на класс."""

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        fd, cls.db_path = tempfile.mkstemp(suffix=".db", prefix="kafedra_test_")
        os.close(fd)
        env = dict(os.environ)
        env.update(KAFEDRA_DB=cls.db_path, KAFEDRA_PORT=str(cls.port), KAFEDRA_HOST="127.0.0.1")
        cls.proc = subprocess.Popen(
            [sys.executable, SERVER_PY, "--port", str(cls.port), "--host", "127.0.0.1"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if cls.proc.poll() is not None:
                _, err = cls.proc.communicate()
                raise RuntimeError("server.py завершился при старте: " + err.decode("utf-8", "replace"))
            try:
                st, _, _ = _http(cls.port, "GET", "/api/state")
                if st == 401:  # сервер поднялся, роутинг и БД работают
                    return
            except OSError:
                pass
            time.sleep(0.05)
        cls.proc.kill()
        cls.proc.wait()
        raise RuntimeError("server.py не ответил на пинг за 20 с")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.wait()
        cls.proc.stdout.close()
        cls.proc.stderr.close()
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(cls.db_path + suffix)
            except FileNotFoundError:
                pass

    # ---------- хелперы ----------
    def req(self, method, path, body=None, token=None, **kw):
        return _http(self.port, method, path, body=body, token=token, **kw)

    def ok(self, method, path, body=None, token=None):
        st, data, _ = self.req(method, path, body, token)
        self.assertEqual(st, 200, f"{method} {path} -> {st}: {data!r}")
        return data

    def err(self, method, path, code, body=None, token=None):
        st, data, _ = self.req(method, path, body, token)
        self.assertEqual(st, code, f"{method} {path} -> {st} (ожидали {code}): {data!r}")
        self.assertIsInstance(data, dict)
        self.assertIn("error", data)
        return data

    def register(self, role="tutor", name=None, email=None, pw="secret123"):
        email = email or f"{role}_{secrets.token_hex(5)}@test.ru"
        name = name or ("Тест Репетиторов" if role == "tutor" else "Тест Учеников")
        data = self.ok("POST", "/api/register", {"name": name, "email": email, "pass": pw, "role": role})
        self.assertIn("token", data)
        return data["token"], email

    def login(self, email, pw):
        return self.ok("POST", "/api/login", {"email": email, "pass": pw})["token"]

    def state(self, token):
        return self.ok("GET", "/api/state", token=token)

    def me(self, token):
        return self.state(token)["me"]

    def mk_course(self, token, title="Математика", **extra):
        body = {"title": title}
        body.update(extra)
        d = self.ok("POST", "/api/courses", body, token)
        return d["courseId"], d["code"]

    def join(self, token, code):
        return self.ok("POST", "/api/join", {"code": code}, token)["courseId"]

    def scenario(self):
        """Репетитор + ученик + курс + подключение. Свои сущности на каждый тест."""
        tutor, tutor_email = self.register("tutor")
        student, student_email = self.register("student")
        cid, code = self.mk_course(tutor)
        self.join(student, code)
        return types.SimpleNamespace(
            tutor=tutor, student=student, tutor_email=tutor_email, student_email=student_email,
            tutor_id=self.me(tutor)["id"], student_id=self.me(student)["id"], course=cid, code=code)

    def mk_hw(self, sc, title="ДЗ", desc="Задание", due=None, token=None, **extra):
        body = {"courseId": sc.course, "title": title, "desc": desc,
                "due": due or _future_date(7) + "T20:00"}
        body.update(extra)
        return self.ok("POST", "/api/homeworks", body, token or sc.tutor)["id"]

    def mk_lesson(self, sc, date=None, time_="17:00", topic="Тема", token=None, **extra):
        body = {"courseId": sc.course, "studentId": sc.student_id,
                "date": date or _future_date(10), "time": time_, "topic": topic}
        body.update(extra)
        return self.ok("POST", "/api/lessons", body, token or sc.tutor)

    def notifs(self, token):
        return self.state(token)["db"]["notifications"]

    def has_notif(self, token, kind=None, contains=None, startswith=None):
        for n in self.notifs(token):
            if kind is not None and n["kind"] != kind:
                continue
            if contains is not None and contains not in n["text"]:
                continue
            if startswith is not None and not n["text"].startswith(startswith):
                continue
            return True
        return False

    @staticmethod
    def find(items, **kw):
        for it in items:
            if all(it.get(k) == v for k, v in kw.items()):
                return it
        return None

    def submit(self, sc, hw_id, text, token=None, **extra):
        body = {"hwId": hw_id, "text": text}
        body.update(extra)
        return self.ok("POST", "/api/submissions", body, token or sc.student)

    def get_sub(self, token, hw_id, student_id):
        return self.find(self.state(token)["db"]["submissions"], hwId=hw_id, studentId=student_id)

    def grade(self, sc, sub_id, grade, comment="", token=None):
        return self.ok("POST", "/api/grade", {"subId": sub_id, "grade": grade, "comment": comment},
                       token or sc.tutor)


# ---------------------------------------------------------------------------
# Регистрация, вход, выход, сессии, базовый HTTP
# ---------------------------------------------------------------------------
class TestAuthAndRegistration(ApiTestCase):

    def test_register_tutor(self):
        token, email = self.register("tutor", name="Анна Соколова")
        me = self.me(token)
        self.assertEqual(me["role"], "tutor")
        self.assertEqual(me["name"], "Анна Соколова")
        self.assertEqual(me["email"], email)
        self.assertIsInstance(me["id"], str)
        self.assertIsInstance(me["createdAt"], int)

    def test_register_student(self):
        token, _ = self.register("student", name="Иван Петров")
        me = self.me(token)
        self.assertEqual(me["role"], "student")
        self.assertEqual(me["name"], "Иван Петров")

    def test_register_welcome_notification(self):
        token, _ = self.register("tutor")
        self.assertTrue(self.has_notif(token, kind="info", startswith="Добро пожаловать"))
        token2, _ = self.register("student")
        self.assertTrue(self.has_notif(token2, kind="info", startswith="Добро пожаловать"))

    def test_register_short_name(self):
        self.err("POST", "/api/register", 400,
                 {"name": "А", "email": "a@b.ru", "pass": "secret123", "role": "tutor"})

    def test_register_bad_email(self):
        for bad in ("not-an-email", "a@b", "@b.ru", "a b@c.ru", ""):
            self.err("POST", "/api/register", 400,
                     {"name": "Имя Фамилия", "email": bad, "pass": "secret123", "role": "tutor"})

    def test_register_short_password(self):
        self.err("POST", "/api/register", 400,
                 {"name": "Имя Фамилия", "email": "short@b.ru", "pass": "12345", "role": "tutor"})

    def test_register_bad_role(self):
        for role in ("admin", "", None):
            self.err("POST", "/api/register", 400,
                     {"name": "Имя Фамилия", "email": "role@b.ru", "pass": "secret123", "role": role})

    def test_register_duplicate_email(self):
        _, email = self.register("tutor")
        data = self.err("POST", "/api/register", 400,
                        {"name": "Другой Человек", "email": email, "pass": "secret123", "role": "student"})
        self.assertIn("уже зарегистрирован", data["error"])

    def test_register_email_normalized_and_case_insensitive(self):
        token, _ = self.register("tutor", email="  MiXeD@Case.Ru  ")
        self.assertEqual(self.me(token)["email"], "mixed@case.ru")
        # дубликат в другом регистре
        self.err("POST", "/api/register", 400,
                 {"name": "Другой Человек", "email": "MIXED@CASE.RU", "pass": "secret123", "role": "student"})
        # вход в другом регистре
        token2 = self.login("MIXED@case.ru", "secret123")
        self.assertEqual(self.me(token2)["id"], self.me(token)["id"])

    def test_login_ok(self):
        _, email = self.register("student", pw="parol123")
        token = self.login(email, "parol123")
        self.assertEqual(self.me(token)["email"], email)

    def test_login_wrong_password(self):
        _, email = self.register("tutor")
        data = self.err("POST", "/api/login", 401, {"email": email, "pass": "wrong-pass"})
        self.assertIn("Неверный email или пароль", data["error"])

    def test_login_unknown_email(self):
        self.err("POST", "/api/login", 401, {"email": "nobody@nowhere.ru", "pass": "secret123"})

    def test_logout_invalidates_token(self):
        token, _ = self.register("tutor")
        self.assertEqual(self.ok("POST", "/api/logout", {}, token), {"ok": True})
        self.err("GET", "/api/state", 401, token=token)

    def test_login_after_logout(self):
        token, email = self.register("tutor")
        self.ok("POST", "/api/logout", {}, token)
        token2 = self.login(email, "secret123")
        self.assertEqual(self.me(token2)["email"], email)
        self.assertNotEqual(token2, token)

    def test_state_requires_auth(self):
        self.err("GET", "/api/state", 401)
        self.err("GET", "/api/state", 401, token="invalid-token-123")

    def test_state_shape(self):
        token, _ = self.register("tutor")
        st = self.state(token)
        self.assertLessEqual({"me", "asset", "db"}, set(st))
        self.assertIsInstance(st["asset"], int)
        self.assertLessEqual({"users", "courses", "enrollments", "lessons", "homeworks",
                              "submissions", "notifications"}, set(st["db"]))
        self.assertLessEqual({"id", "name", "email", "role", "createdAt"}, set(st["me"]))
        # пароль не должен попадать в публичное представление пользователя
        self.assertNotIn("pass", st["me"])
        for u in st["db"]["users"]:
            self.assertNotIn("pass", u)

    def test_malformed_json_body(self):
        st, data, _ = self.req("POST", "/api/login", raw=b'{"broken"')
        self.assertEqual(st, 400)
        self.assertIn("Некорректный JSON", data["error"])

    def test_unknown_paths(self):
        token, _ = self.register("tutor")
        self.err("POST", "/api/nope", 404, {}, token)
        self.err("GET", "/api/nope", 404)

    def test_index_served(self):
        for path in ("/", "/index.html"):
            st, data, hdrs = self.req("GET", path)
            self.assertEqual(st, 200)
            self.assertIn("text/html", hdrs.get("content-type", ""))
            self.assertIn(b"html", data.lower())


# ---------------------------------------------------------------------------
# Демо-вход
# ---------------------------------------------------------------------------
class TestDemo(ApiTestCase):

    def test_demo_tutor(self):
        token = self.ok("POST", "/api/demo", {"role": "tutor"})["token"]
        me = self.me(token)
        self.assertEqual(me["email"], "demo@kafedra.ru")
        self.assertEqual(me["role"], "tutor")
        course = self.find(self.state(token)["db"]["courses"], code="MATH24")
        self.assertIsNotNone(course)
        self.assertEqual(course["tutorId"], me["id"])

    def test_demo_student(self):
        token = self.ok("POST", "/api/demo", {"role": "student"})["token"]
        me = self.me(token)
        self.assertEqual(me["email"], "student@kafedra.ru")
        self.assertEqual(me["role"], "student")
        db = self.state(token)["db"]
        course = self.find(db["courses"], code="MATH24")
        self.assertIsNotNone(self.find(db["enrollments"], courseId=course["id"], studentId=me["id"]))
        self.assertEqual(len([l for l in db["lessons"] if l["studentId"] == me["id"]]), 4)
        self.assertEqual(len(db["homeworks"]), 2)
        self.assertEqual(len(db["submissions"]), 1)

    def test_demo_login_with_password(self):
        self.ok("POST", "/api/demo", {"role": "tutor"})
        t1 = self.login("demo@kafedra.ru", "demo123")
        self.assertEqual(self.me(t1)["role"], "tutor")
        t2 = self.login("student@kafedra.ru", "demo123")
        self.assertEqual(self.me(t2)["role"], "student")

    def test_demo_idempotent(self):
        self.ok("POST", "/api/demo", {"role": "tutor"})
        token = self.ok("POST", "/api/demo", {"role": "tutor"})["token"]
        db = self.state(token)["db"]
        self.assertEqual(len([c for c in db["courses"] if c["code"] == "MATH24"]), 1)
        self.assertEqual(len([u for u in db["users"] if u["email"] == "demo@kafedra.ru"]), 1)
        self.assertEqual(len([u for u in db["users"] if u["email"] == "student@kafedra.ru"]), 1)


# ---------------------------------------------------------------------------
# Курсы и подключение по коду
# ---------------------------------------------------------------------------
class TestCoursesAndJoin(ApiTestCase):

    def test_create_course_fields(self):
        token, _ = self.register("tutor")
        cid, code = self.mk_course(token, title="Физика ЕГЭ", subject="Физика", desc="Описание курса")
        course = self.find(self.state(token)["db"]["courses"], id=cid)
        self.assertIsNotNone(course)
        self.assertEqual(course["title"], "Физика ЕГЭ")
        self.assertEqual(course["subject"], "Физика")
        self.assertEqual(course["desc"], "Описание курса")
        self.assertEqual(course["tutorId"], self.me(token)["id"])
        self.assertEqual(course["code"], code)
        self.assertRegex(code, r"^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{6}$")
        self.assertIsInstance(course["createdAt"], int)

    def test_create_course_defaults(self):
        token, _ = self.register("tutor")
        cid, _ = self.mk_course(token, title="Без предмета")
        course = self.find(self.state(token)["db"]["courses"], id=cid)
        self.assertEqual(course["subject"], "Другое")
        self.assertEqual(course["desc"], "")

    def test_create_course_empty_title(self):
        token, _ = self.register("tutor")
        self.err("POST", "/api/courses", 400, {"title": "   "}, token)

    def test_student_cannot_create_course(self):
        token, _ = self.register("student")
        self.err("POST", "/api/courses", 403, {"title": "Курс"}, token)

    def test_create_course_requires_auth(self):
        self.err("POST", "/api/courses", 401, {"title": "Курс"})

    def test_join(self):
        sc = self.scenario()
        enr = self.find(self.state(sc.tutor)["db"]["enrollments"], courseId=sc.course, studentId=sc.student_id)
        self.assertIsNotNone(enr)
        self.assertIsInstance(enr["joinedAt"], int)
        # уведомления обеим сторонам
        self.assertTrue(self.has_notif(sc.tutor, kind="student", contains="подключился к курсу"))
        self.assertTrue(self.has_notif(sc.student, kind="info", contains="Вы подключены к курсу"))
        n = next(n for n in self.notifs(sc.student) if n["kind"] == "info" and "Вы подключены" in n["text"])
        self.assertEqual(n["link"], {"courseId": sc.course, "tab": "schedule"})

    def test_join_lowercase_code(self):
        tutor, _ = self.register("tutor")
        student, _ = self.register("student")
        _, code = self.mk_course(tutor)
        cid = self.join(student, code.lower())
        self.assertIsNotNone(self.find(self.state(student)["db"]["enrollments"], courseId=cid, studentId=self.me(student)["id"]))

    def test_join_wrong_code(self):
        token, _ = self.register("student")
        data = self.err("POST", "/api/join", 400, {"code": "ZZZZZZ"}, token)
        self.assertIn("не найден", data["error"])

    def test_join_twice(self):
        sc = self.scenario()
        data = self.err("POST", "/api/join", 400, {"code": sc.code}, sc.student)
        self.assertIn("уже подключены", data["error"])

    def test_tutor_cannot_join(self):
        sc = self.scenario()
        self.err("POST", "/api/join", 403, {"code": sc.code}, sc.tutor)

    def test_join_requires_auth(self):
        self.err("POST", "/api/join", 401, {"code": "ABC234"})


# ---------------------------------------------------------------------------
# Занятия: одиночные, серии по дням недели, редактирование, удаление
# ---------------------------------------------------------------------------
class TestLessons(ApiTestCase):

    def test_single_lesson(self):
        sc = self.scenario()
        date = _future_date(10)
        res = self.mk_lesson(sc, date=date, time_="18:30", topic="Тригонометрия", duration=90)
        self.assertEqual(res["count"], 1)
        lesson = self.find(self.state(sc.tutor)["db"]["lessons"], id=res["id"])
        self.assertIsNotNone(lesson)
        for k, v in {"courseId": sc.course, "studentId": sc.student_id, "date": date, "time": "18:30",
                     "duration": 90, "topic": "Тригонометрия", "reminded": False,
                     "seriesId": None, "seriesIdx": 0}.items():
            self.assertEqual(lesson[k], v, k)
        # ученик видит своё занятие
        self.assertIsNotNone(self.find(self.state(sc.student)["db"]["lessons"], id=res["id"]))
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="Назначено занятие"))

    def test_lesson_default_duration(self):
        sc = self.scenario()
        res = self.mk_lesson(sc)
        lesson = self.find(self.state(sc.tutor)["db"]["lessons"], id=res["id"])
        self.assertEqual(lesson["duration"], 60)

    def test_lesson_bad_date_format(self):
        sc = self.scenario()
        self.err("POST", "/api/lessons", 400,
                 {"courseId": sc.course, "studentId": sc.student_id, "date": "01.01.2027",
                  "time": "17:00", "topic": "Тема"}, sc.tutor)

    def test_lesson_bad_time_format(self):
        sc = self.scenario()
        self.err("POST", "/api/lessons", 400,
                 {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                  "time": "17-00", "topic": "Тема"}, sc.tutor)

    def test_lesson_invalid_calendar_date_rejected(self):
        # БАГ: «2026-02-30» проходит regex, но падает в fromisoformat -> 500.
        # После исправления станет 400 — тест принимает любой отказ (>=400).
        sc = self.scenario()
        st, data, _ = self.req("POST", "/api/lessons",
                               {"courseId": sc.course, "studentId": sc.student_id,
                                "date": "2027-02-30", "time": "17:00", "topic": "Тема"}, sc.tutor)
        self.assertGreaterEqual(st, 400)
        self.assertEqual([l for l in self.state(sc.tutor)["db"]["lessons"]
                          if l["courseId"] == sc.course], [])

    def test_lesson_missing_topic(self):
        sc = self.scenario()
        self.err("POST", "/api/lessons", 400,
                 {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                  "time": "17:00", "topic": "  "}, sc.tutor)

    def test_lesson_unenrolled_student(self):
        sc = self.scenario()
        other, _ = self.register("student")
        other_id = self.me(other)["id"]
        data = self.err("POST", "/api/lessons", 400,
                        {"courseId": sc.course, "studentId": other_id, "date": _future_date(),
                         "time": "17:00", "topic": "Тема"}, sc.tutor)
        self.assertIn("не подключён", data["error"])

    def test_lesson_other_tutor_forbidden(self):
        sc = self.scenario()
        other, _ = self.register("tutor")
        self.err("POST", "/api/lessons", 403,
                 {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                  "time": "17:00", "topic": "Тема"}, other)

    def test_lesson_student_forbidden(self):
        sc = self.scenario()
        self.err("POST", "/api/lessons", 403,
                 {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                  "time": "17:00", "topic": "Тема"}, sc.student)

    def test_series_weekdays(self):
        sc = self.scenario()
        start = _next_weekday(0)  # понедельник
        res = self.mk_lesson(sc, date=start.isoformat(), time_="17:00", topic="", duration=45,
                             series={"weekdays": [{"weekday": 0, "time": "17:00"},
                                                  {"weekday": 2, "time": "18:30"}],
                                     "count": 5, "topics": ["Алгебра", "Геометрия"]})
        self.assertEqual(res["count"], 5)
        all_lessons = self.state(sc.tutor)["db"]["lessons"]
        series_id = self.find(all_lessons, id=res["id"])["seriesId"]
        lessons = sorted((l for l in all_lessons if l["seriesId"] == series_id),
                         key=lambda l: l["seriesIdx"])
        self.assertEqual(len(lessons), 5)
        self.assertEqual(lessons[0]["id"], res["id"])
        self.assertEqual(len({l["seriesId"] for l in lessons}), 1)
        expected_dates = [start + datetime.timedelta(days=n) for n in (0, 2, 7, 9, 14)]
        expected_times = ["17:00", "18:30", "17:00", "18:30", "17:00"]
        expected_topics = ["Алгебра", "Геометрия", "Алгебра", "Геометрия", "Алгебра"]
        for i, l in enumerate(lessons):
            self.assertEqual(l["date"], expected_dates[i].isoformat())
            self.assertEqual(l["time"], expected_times[i])
            self.assertEqual(l["topic"], expected_topics[i])
            self.assertEqual(l["duration"], 45)
            self.assertEqual(l["seriesIdx"], i)
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="Назначена серия из 5 занятий"))

    def test_series_until_date(self):
        sc = self.scenario()
        start = _next_weekday(0)
        until = (start + datetime.timedelta(days=21)).isoformat()
        res = self.mk_lesson(sc, date=start.isoformat(), topic="Тема",
                             series={"weekdays": [{"weekday": 0, "time": "17:00"}],
                                     "count": 10, "until": until})
        self.assertEqual(res["count"], 4)  # 0, 7, 14, 21 дней — граница включительно

    def test_series_count_bounds(self):
        # Примечание: count=0 сервер молча превращает в 1 (`count or 1`) — quirk,
        # зафиксирован в отчёте; здесь проверяем гарантированные отказы.
        sc = self.scenario()
        for count in (-1, 61):
            self.err("POST", "/api/lessons", 400,
                     {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                      "time": "17:00", "topic": "Тема",
                      "series": {"weekdays": [{"weekday": 0, "time": "17:00"}], "count": count}}, sc.tutor)

    def test_series_requires_weekdays(self):
        sc = self.scenario()
        data = self.err("POST", "/api/lessons", 400,
                        {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                         "time": "17:00", "topic": "Тема", "series": {"count": 3}}, sc.tutor)
        self.assertIn("день недели", data["error"])

    def test_series_empty_until(self):
        sc = self.scenario()
        start = _next_weekday(0)
        self.err("POST", "/api/lessons", 400,
                 {"courseId": sc.course, "studentId": sc.student_id, "date": start.isoformat(),
                  "time": "17:00", "topic": "Тема",
                  "series": {"weekdays": [{"weekday": 0, "time": "17:00"}], "count": 5,
                             "until": (start - datetime.timedelta(days=1)).isoformat()}}, sc.tutor)

    def test_series_bad_weekday(self):
        sc = self.scenario()
        for wd in (7, -1, "0"):
            self.err("POST", "/api/lessons", 400,
                     {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                      "time": "17:00", "topic": "Тема",
                      "series": {"weekdays": [{"weekday": wd, "time": "17:00"}], "count": 2}}, sc.tutor)

    def test_edit_single_lesson(self):
        sc = self.scenario()
        d1, d2 = _future_date(10), _future_date(11)
        r1 = self.mk_lesson(sc, date=d1, time_="17:00", topic="Старая тема")
        r2 = self.mk_lesson(sc, date=d2, time_="17:00", topic="Другое занятие")
        new_date = (datetime.date.fromisoformat(d1) + datetime.timedelta(days=1)).isoformat()
        res = self.ok("POST", "/api/lessons/edit",
                      {"id": r1["id"], "date": new_date, "time": "19:00",
                       "topic": "Новая тема", "duration": 120}, sc.tutor)
        self.assertEqual(res["count"], 1)
        lessons = self.state(sc.tutor)["db"]["lessons"]
        l1 = self.find(lessons, id=r1["id"])
        self.assertEqual((l1["date"], l1["time"], l1["topic"], l1["duration"]),
                         (new_date, "19:00", "Новая тема", 120))
        l2 = self.find(lessons, id=r2["id"])  # соседнее занятие не тронуто
        self.assertEqual((l2["date"], l2["time"], l2["topic"]), (d2, "17:00", "Другое занятие"))
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="перенесено"))

    def test_edit_chain_from_second(self):
        sc = self.scenario()
        start = _next_weekday(0)
        self.mk_lesson(sc, date=start.isoformat(), time_="17:00", topic="",
                       series={"weekdays": [{"weekday": 0, "time": "17:00"}],
                               "count": 4, "topics": ["Т1", "Т2"]})
        lessons = sorted((l for l in self.state(sc.tutor)["db"]["lessons"]
                          if l["seriesId"] and l["courseId"] == sc.course),
                         key=lambda l: l["seriesIdx"])
        second = lessons[1]
        new_date = (datetime.date.fromisoformat(second["date"]) + datetime.timedelta(days=2)).isoformat()
        res = self.ok("POST", "/api/lessons/edit",
                      {"id": second["id"], "date": new_date, "time": "19:00",
                       "topic": "Общая тема", "duration": 90, "scope": "chain"}, sc.tutor)
        self.assertEqual(res["count"], 3)
        after = {l["id"]: l for l in self.state(sc.tutor)["db"]["lessons"]}
        # первое занятие не тронуто
        l0 = after[lessons[0]["id"]]
        self.assertEqual((l0["date"], l0["time"], l0["topic"], l0["duration"]),
                         (lessons[0]["date"], "17:00", "Т1", 60))
        # остальные сдвинуты на ту же дельту (+2 дня, +2 часа), тема/длительность общие
        for old in lessons[1:]:
            l = after[old["id"]]
            exp_date = (datetime.date.fromisoformat(old["date"]) + datetime.timedelta(days=2)).isoformat()
            self.assertEqual(l["date"], exp_date)
            self.assertEqual(l["time"], "19:00")
            self.assertEqual(l["topic"], "Общая тема")
            self.assertEqual(l["duration"], 90)
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="изменена: 3 шт."))

    def test_edit_chain_scope_on_single_lesson(self):
        sc = self.scenario()
        r = self.mk_lesson(sc)
        res = self.ok("POST", "/api/lessons/edit",
                      {"id": r["id"], "date": _future_date(12), "time": "17:00",
                       "topic": "Тема", "scope": "chain"}, sc.tutor)
        self.assertEqual(res["count"], 1)

    def test_edit_validation(self):
        sc = self.scenario()
        r = self.mk_lesson(sc)
        self.err("POST", "/api/lessons/edit", 400,
                 {"id": r["id"], "date": _future_date(), "time": "17:00", "topic": ""}, sc.tutor)
        self.err("POST", "/api/lessons/edit", 400,
                 {"id": r["id"], "date": "bad", "time": "17:00", "topic": "Тема"}, sc.tutor)

    def test_edit_missing_lesson(self):
        sc = self.scenario()
        self.err("POST", "/api/lessons/edit", 404,
                 {"id": "nope", "date": _future_date(), "time": "17:00", "topic": "Тема"}, sc.tutor)

    def test_edit_other_tutor_forbidden(self):
        sc = self.scenario()
        r = self.mk_lesson(sc)
        other, _ = self.register("tutor")
        self.err("POST", "/api/lessons/edit", 403,
                 {"id": r["id"], "date": _future_date(), "time": "17:00", "topic": "Тема"}, other)

    def test_delete_lesson(self):
        sc = self.scenario()
        r = self.mk_lesson(sc, topic="Удаляемое")
        self.assertEqual(self.ok("DELETE", f"/api/lessons/{r['id']}", token=sc.tutor), {"ok": True})
        self.assertIsNone(self.find(self.state(sc.tutor)["db"]["lessons"], id=r["id"]))
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="отменено"))

    def test_delete_unauth_rejected(self):
        # БАГ do_DELETE: без токена соединение рвётся без ответа (ожидался 401).
        # Тест проверяет главное: отказа (не 2xx) и что занятие НЕ удалено.
        sc = self.scenario()
        r = self.mk_lesson(sc)
        st, _, _ = self.req("DELETE", f"/api/lessons/{r['id']}", tolerant=True)
        self.assertTrue(st is None or st >= 400, f"ожидали отказ, получили {st}")
        self.assertIsNotNone(self.find(self.state(sc.tutor)["db"]["lessons"], id=r["id"]))

    def test_delete_missing_rejected(self):
        sc = self.scenario()
        st, _, _ = self.req("DELETE", "/api/lessons/nonexistent", token=sc.tutor, tolerant=True)
        self.assertTrue(st is None or st >= 400, f"ожидали отказ, получили {st}")

    def test_delete_other_tutor_rejected(self):
        sc = self.scenario()
        r = self.mk_lesson(sc)
        other, _ = self.register("tutor")
        st, _, _ = self.req("DELETE", f"/api/lessons/{r['id']}", token=other, tolerant=True)
        self.assertTrue(st is None or st >= 400, f"ожидали отказ, получили {st}")
        self.assertIsNotNone(self.find(self.state(sc.tutor)["db"]["lessons"], id=r["id"]))


# ---------------------------------------------------------------------------
# Домашние задания: обычные, тесты, вопросы, файлы, валидация
# ---------------------------------------------------------------------------
class TestHomeworks(ApiTestCase):

    def test_create_text_hw(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, title="Вариант №7", desc="Решите задания", due="2027-01-15T20:00")
        hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        self.assertIsNotNone(hw)
        for k, v in {"courseId": sc.course, "title": "Вариант №7", "desc": "Решите задания",
                     "due": "2027-01-15T20:00", "studentId": None, "kind": "text",
                     "allowEdit": "until_grade", "questions": [], "files": []}.items():
            self.assertEqual(hw[k], v, k)
        self.assertTrue(self.has_notif(sc.student, kind="hw", contains="Новое ДЗ"))
        n = next(n for n in self.notifs(sc.student) if n["kind"] == "hw")
        self.assertEqual(n["link"], {"courseId": sc.course, "tab": "hw", "hwId": hid})

    def test_hw_missing_fields(self):
        sc = self.scenario()
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "", "desc": "d", "due": "2027-01-15T20:00"}, sc.tutor)
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t", "desc": "d", "due": ""}, sc.tutor)
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t", "desc": "", "due": "2027-01-15T20:00"}, sc.tutor)

    def test_hw_personalized(self):
        sc = self.scenario()
        other, _ = self.register("student")
        self.join(other, sc.code)
        other_id = self.me(other)["id"]
        hid = self.mk_hw(sc, title="Личное ДЗ", studentId=sc.student_id)
        hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        self.assertEqual(hw["studentId"], sc.student_id)
        self.assertTrue(self.has_notif(sc.student, kind="hw", contains="Личное ДЗ"))
        self.assertFalse(self.has_notif(other, kind="hw", contains="Личное ДЗ"))

    def test_hw_unenrolled_student(self):
        sc = self.scenario()
        other, _ = self.register("student")
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t", "desc": "d", "due": "2027-01-15T20:00",
                  "studentId": self.me(other)["id"]}, sc.tutor)

    def test_hw_student_and_other_tutor_forbidden(self):
        sc = self.scenario()
        other, _ = self.register("tutor")
        body = {"courseId": sc.course, "title": "t", "desc": "d", "due": "2027-01-15T20:00"}
        self.err("POST", "/api/homeworks", 403, body, sc.student)
        self.err("POST", "/api/homeworks", 403, body, other)

    def test_create_test_hw_questions(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, title="Тест", desc="", kind="test", questions=[
            {"text": "2+2=?", "qtype": "input", "correct": "4"},
            {"text": "Столица РФ?", "qtype": "choice", "options": ["Москва", "Париж", "Берлин"],
             "correct": "Москва"},
        ])
        tutor_hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        self.assertEqual(tutor_hw["kind"], "test")
        self.assertEqual(len(tutor_hw["questions"]), 2)
        q1, q2 = tutor_hw["questions"]
        self.assertEqual(q1["qtype"], "input")
        self.assertEqual(q1["correct"], "4")
        self.assertEqual(q2["qtype"], "choice")
        self.assertEqual(q2["options"], ["Москва", "Париж", "Берлин"])
        self.assertEqual(q2["correct"], "Москва")
        # ученик видит вопросы и варианты, но НЕ правильные ответы до сдачи
        stud_hw = self.find(self.state(sc.student)["db"]["homeworks"], id=hid)
        for q in stud_hw["questions"]:
            self.assertNotIn("correct", q)
        self.assertEqual(stud_hw["questions"][1]["options"], ["Москва", "Париж", "Берлин"])
        self.assertTrue(self.has_notif(sc.student, kind="hw", contains="Тест"))

    def test_hw_test_requires_questions(self):
        sc = self.scenario()
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t", "desc": "", "due": "2027-01-15T20:00",
                  "kind": "test", "questions": []}, sc.tutor)

    def test_hw_choice_min_options(self):
        sc = self.scenario()
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t", "desc": "", "due": "2027-01-15T20:00",
                  "kind": "test", "questions": [
                      {"text": "q", "qtype": "choice", "options": ["один"], "correct": "один"}]}, sc.tutor)

    def test_hw_choice_correct_must_be_option(self):
        sc = self.scenario()
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t", "desc": "", "due": "2027-01-15T20:00",
                  "kind": "test", "questions": [
                      {"text": "q", "qtype": "choice", "options": ["а", "б"], "correct": "в"}]}, sc.tutor)

    def test_hw_too_many_questions(self):
        sc = self.scenario()
        qs = [{"text": f"Вопрос {i}"} for i in range(31)]
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t", "desc": "", "due": "2027-01-15T20:00",
                  "kind": "test", "questions": qs}, sc.tutor)

    def test_hw_allow_edit_modes(self):
        sc = self.scenario()
        for mode, expected in (("never", "never"), ("always", "always"),
                               ("until_grade", "until_grade"), ("bogus", "until_grade")):
            hid = self.mk_hw(sc, title=f"Режим {mode}", allowEdit=mode)
            hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
            self.assertEqual(hw["allowEdit"], expected)

    def test_hw_files_meta(self):
        sc = self.scenario()
        blob = bytes(range(256))
        hid = self.mk_hw(sc, files=[{"name": "материалы.bin", "mime": "application/octet-stream",
                                     "data": _b64(blob)}])
        hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        self.assertEqual(len(hw["files"]), 1)
        meta = hw["files"][0]
        self.assertEqual(meta["name"], "материалы.bin")
        self.assertEqual(meta["size"], len(blob))
        self.assertEqual(meta["mime"], "application/octet-stream")
        self.assertIsInstance(meta["id"], str)

    def test_hw_file_limit_and_rollback(self):
        sc = self.scenario()
        files = [{"name": f"f{i}.txt", "data": _b64(b"x")} for i in range(6)]
        data = self.err("POST", "/api/homeworks", 400,
                        {"courseId": sc.course, "title": "t", "desc": "d",
                         "due": "2027-01-15T20:00", "files": files}, sc.tutor)
        self.assertIn("Не больше 5", data["error"])
        # ошибка откатывает всю транзакцию — ДЗ не создано
        # (фильтр по курсу: /api/state отдаёт ДЗ всех курсов, см. баг утечки в отчёте)
        self.assertEqual([h for h in self.state(sc.tutor)["db"]["homeworks"]
                          if h["courseId"] == sc.course], [])

    def test_hw_file_bad_base64_and_empty(self):
        sc = self.scenario()
        base = {"courseId": sc.course, "title": "t", "desc": "d", "due": "2027-01-15T20:00"}
        self.err("POST", "/api/homeworks", 400,
                 dict(base, files=[{"name": "bad.bin", "data": "!!!not-base64!!!"}]), sc.tutor)
        self.err("POST", "/api/homeworks", 400,
                 dict(base, files=[{"name": "empty.bin", "data": ""}]), sc.tutor)

    def test_question_files(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, title="Тест с файлами", desc="", kind="test", questions=[
            {"text": "q", "files": [{"name": "условие.png", "mime": "image/png", "data": _b64(b"\x89PNG")}]},
        ])
        hw = self.find(self.state(sc.student)["db"]["homeworks"], id=hid)
        self.assertEqual(len(hw["questions"][0]["files"]), 1)
        self.assertEqual(hw["questions"][0]["files"][0]["name"], "условие.png")
        # больше 3 файлов на вопрос — отказ, ДЗ не создано (откат)
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "t2", "desc": "", "due": "2027-01-15T20:00",
                  "kind": "test", "questions": [
                      {"text": "q", "files": [{"name": f"f{i}.png", "data": _b64(b"x")} for i in range(4)]}]},
                 sc.tutor)
        self.assertIsNone(self.find(self.state(sc.tutor)["db"]["homeworks"], title="t2"))

    def test_hw_file_name_sanitized(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, files=[{"name": "../../evil.txt", "data": _b64(b"x")}])
        hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        self.assertEqual(hw["files"][0]["name"], "evil.txt")


# ---------------------------------------------------------------------------
# Сдачи и оценки
# ---------------------------------------------------------------------------
class TestSubmissionsAndGrades(ApiTestCase):

    def test_submit_text(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "Мой ответ")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.assertIsNotNone(sub)
        self.assertEqual(sub["text"], "Мой ответ")
        self.assertEqual(sub["edits"], 0)
        self.assertIsNone(sub["grade"])
        self.assertEqual(sub["comment"], "")
        self.assertIsNone(sub["gradedAt"])
        self.assertIsInstance(sub["submittedAt"], int)
        self.assertEqual(len(sub["versions"]), 1)
        self.assertEqual(sub["versions"][0]["idx"], 1)
        self.assertEqual(sub["versions"][0]["text"], "Мой ответ")
        self.assertTrue(self.has_notif(sc.tutor, kind="submission", contains="сдал работу"))

    def test_submit_empty_text(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.err("POST", "/api/submissions", 400, {"hwId": hid, "text": "   "}, sc.student)

    def test_submit_missing_hw(self):
        sc = self.scenario()
        self.err("POST", "/api/submissions", 404, {"hwId": "nope", "text": "ответ"}, sc.student)

    def test_submit_not_enrolled(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        other, _ = self.register("student")
        self.err("POST", "/api/submissions", 403, {"hwId": hid, "text": "ответ"}, other)

    def test_submit_personalized_other_student(self):
        sc = self.scenario()
        other, _ = self.register("student")
        self.join(other, sc.code)
        hid = self.mk_hw(sc, studentId=sc.student_id)
        self.err("POST", "/api/submissions", 403, {"hwId": hid, "text": "ответ"}, other)

    def test_submit_test_answers_and_correct_reveal(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, title="Тест", desc="", kind="test", questions=[
            {"text": "2+2=?", "qtype": "input", "correct": "4"},
            {"text": "Столица РФ?", "qtype": "choice", "options": ["Москва", "Париж"], "correct": "Москва"},
        ])
        qs = self.find(self.state(sc.student)["db"]["homeworks"], id=hid)["questions"]
        answers = {qs[0]["id"]: "4", qs[1]["id"]: "Москва"}
        self.submit(sc, hid, json.dumps(answers, ensure_ascii=False))
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(json.loads(sub["text"]), answers)
        # после сдачи правильные ответы открываются ученику (автопроверка на клиенте)
        qs_after = self.find(self.state(sc.student)["db"]["homeworks"], id=hid)["questions"]
        self.assertEqual(qs_after[0]["correct"], "4")
        self.assertEqual(qs_after[1]["correct"], "Москва")

    def test_submit_test_validation(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, title="Тест", desc="", kind="test", questions=[
            {"text": "q1"}, {"text": "q2"}])
        qs = self.find(self.state(sc.student)["db"]["homeworks"], id=hid)["questions"]
        # не все вопросы отвечены
        data = self.err("POST", "/api/submissions", 400,
                        {"hwId": hid, "text": json.dumps({qs[0]["id"]: "ответ"})}, sc.student)
        self.assertIn("Ответьте на все вопросы", data["error"])
        # не JSON / не словарь
        self.err("POST", "/api/submissions", 400, {"hwId": hid, "text": "просто текст"}, sc.student)
        self.err("POST", "/api/submissions", 400, {"hwId": hid, "text": json.dumps(["a", "b"])}, sc.student)
        self.assertIsNone(self.get_sub(sc.student, hid, sc.student_id))

    def test_grade_and_notification(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, title="Проверяемое ДЗ")
        self.submit(sc, hid, "ответ")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.grade(sc, sub["id"], 5, "Отлично!")
        graded = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(graded["grade"], 5)
        self.assertEqual(graded["comment"], "Отлично!")
        self.assertIsInstance(graded["gradedAt"], int)
        # оценка проставляется в последней версии истории
        self.assertEqual(graded["versions"][-1]["grade"], 5)
        self.assertEqual(graded["versions"][-1]["comment"], "Отлично!")
        self.assertTrue(self.has_notif(sc.student, kind="grade", contains="оценка 5/5"))
        self.assertTrue(self.has_notif(sc.student, kind="grade", contains="Отлично!"))

    def test_grade_all_values_2_to_5(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "ответ")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        for g in (2, 3, 4, 5):
            self.grade(sc, sub["id"], g)
            self.assertEqual(self.get_sub(sc.student, hid, sc.student_id)["grade"], g)

    def test_grade_out_of_range(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "ответ")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        for g in (0, 1, 6, 100):
            data = self.err("POST", "/api/grade", 400, {"subId": sub["id"], "grade": g}, sc.tutor)
            self.assertIn("Оценка от 2 до 5", data["error"])
        self.assertIsNone(self.get_sub(sc.student, hid, sc.student_id)["grade"])

    def test_grade_missing_value_rejected(self):
        # БАГ: отсутствие grade -> TypeError -> 500 (ожидался 400).
        # Тест принимает любой отказ (>=400), чтобы пройти и после исправления.
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "ответ")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        st, _, _ = self.req("POST", "/api/grade", {"subId": sub["id"]}, sc.tutor)
        self.assertGreaterEqual(st, 400)
        self.assertIsNone(self.get_sub(sc.student, hid, sc.student_id)["grade"])

    def test_grade_permissions(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "ответ")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        other_tutor, _ = self.register("tutor")
        self.err("POST", "/api/grade", 403, {"subId": sub["id"], "grade": 5}, sc.student)
        self.err("POST", "/api/grade", 403, {"subId": sub["id"], "grade": 5}, other_tutor)
        self.err("POST", "/api/grade", 404, {"subId": "nope", "grade": 5}, sc.tutor)
        self.err("POST", "/api/grade", 401, {"subId": sub["id"], "grade": 5})


# ---------------------------------------------------------------------------
# Три режима изменения ответа + история версий
# ---------------------------------------------------------------------------
class TestEditModesAndHistory(ApiTestCase):

    def _mk_submitted(self, allow_edit):
        sc = self.scenario()
        hid = self.mk_hw(sc, title=f"ДЗ {allow_edit}", allowEdit=allow_edit)
        self.submit(sc, hid, "версия 1")
        return sc, hid

    def test_edit_before_grade_until_grade(self):
        sc, hid = self._mk_submitted("until_grade")
        self.submit(sc, hid, "версия 2")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(sub["text"], "версия 2")
        self.assertEqual(sub["edits"], 1)
        self.assertEqual(len(sub["versions"]), 2)
        self.assertEqual(sub["versions"][0]["text"], "версия 1")
        self.assertEqual(sub["versions"][1]["text"], "версия 2")
        self.assertEqual(sub["versions"][1]["idx"], 2)
        self.assertTrue(self.has_notif(sc.tutor, kind="submission", contains="изменил работу"))

    def test_edit_after_grade_until_grade_blocked(self):
        sc, hid = self._mk_submitted("until_grade")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.grade(sc, sub["id"], 4, "комментарий")
        data = self.err("POST", "/api/submissions", 400, {"hwId": hid, "text": "версия 2"}, sc.student)
        self.assertIn("уже оценена", data["error"])
        after = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(after["text"], "версия 1")
        self.assertEqual(after["edits"], 0)
        self.assertEqual(after["grade"], 4)

    def test_never_mode_blocks_any_edit(self):
        sc, hid = self._mk_submitted("never")
        data = self.err("POST", "/api/submissions", 400, {"hwId": hid, "text": "версия 2"}, sc.student)
        self.assertIn("запретил изменять", data["error"])
        after = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(after["text"], "версия 1")
        self.assertEqual(after["edits"], 0)

    def test_always_mode_resets_grade(self):
        sc, hid = self._mk_submitted("always")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.grade(sc, sub["id"], 3, "старый комментарий")
        self.submit(sc, hid, "версия 2")
        after = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(after["text"], "версия 2")
        self.assertEqual(after["edits"], 1)
        self.assertIsNone(after["grade"])
        self.assertEqual(after["comment"], "")
        self.assertIsNone(after["gradedAt"])
        # история: старая версия хранит оценку на момент сдачи, новая — без оценки
        self.assertEqual(len(after["versions"]), 2)
        self.assertEqual(after["versions"][0]["grade"], 3)
        self.assertEqual(after["versions"][0]["comment"], "старый комментарий")
        self.assertEqual(after["versions"][0]["text"], "версия 1")
        self.assertIsNone(after["versions"][1]["grade"])
        self.assertEqual(after["versions"][1]["text"], "версия 2")
        self.assertTrue(self.has_notif(sc.tutor, kind="submission", contains="оценка сброшена"))
        # повторная оценка попадает в новую версию
        self.grade(sc, after["id"], 5, "новый комментарий")
        final = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(final["grade"], 5)
        self.assertEqual(final["versions"][0]["grade"], 3)
        self.assertEqual(final["versions"][1]["grade"], 5)
        self.assertEqual(final["versions"][1]["comment"], "новый комментарий")

    def test_always_mode_edit_before_grade(self):
        sc, hid = self._mk_submitted("always")
        self.submit(sc, hid, "версия 2")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(sub["edits"], 1)
        self.assertIsNone(sub["grade"])
        self.assertEqual(len(sub["versions"]), 2)

    def test_history_grows_with_each_edit(self):
        sc, hid = self._mk_submitted("always")
        for i in range(2, 6):
            self.submit(sc, hid, f"версия {i}")
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(sub["edits"], 4)
        self.assertEqual([v["idx"] for v in sub["versions"]], [1, 2, 3, 4, 5])
        self.assertEqual([v["text"] for v in sub["versions"]],
                         ["версия 1", "версия 2", "версия 3", "версия 4", "версия 5"])
        # история видна и репетитору
        tutor_sub = self.get_sub(sc.tutor, hid, sc.student_id)
        self.assertEqual(len(tutor_sub["versions"]), 5)

    def test_edit_with_files_history(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, allowEdit="always")
        self.submit(sc, hid, "с файлом", addFiles=[{"name": "работа.txt", "data": _b64(b"answer")}])
        sub = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(sub["versions"][0]["files"], ["работа.txt"])
        fid = sub["files"][0]["id"]
        # правка: убираем старый файл, добавляем новый
        self.submit(sc, hid, "без старого файла", removeFileIds=[fid],
                    addFiles=[{"name": "новое.txt", "data": _b64(b"new")}])
        after = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual([f["name"] for f in after["files"]], ["новое.txt"])
        self.assertEqual(after["versions"][0]["files"], ["работа.txt"])
        self.assertEqual(after["versions"][1]["files"], ["новое.txt"])
        # удалённый файл больше не скачивается
        self.err("GET", f"/api/files/{fid}", 404, token=sc.student)

    def test_submission_file_limit(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        files = [{"name": f"f{i}.txt", "data": _b64(b"x")} for i in range(6)]
        data = self.err("POST", "/api/submissions", 400,
                        {"hwId": hid, "text": "ответ", "addFiles": files}, sc.student)
        self.assertIn("Не больше 5", data["error"])
        # откат: сдача не создана
        self.assertIsNone(self.get_sub(sc.student, hid, sc.student_id))


# ---------------------------------------------------------------------------
# Файлы: загрузка, скачивание, права доступа
# ---------------------------------------------------------------------------
class TestFiles(ApiTestCase):

    def _hw_with_file(self, sc, name="материалы.png", mime="image/png", blob=None):
        blob = blob if blob is not None else b"\x89PNG\r\n\x1a\n" + bytes(range(256))
        hid = self.mk_hw(sc, files=[{"name": name, "mime": mime, "data": _b64(blob)}])
        hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        return hid, hw["files"][0]["id"], blob

    def test_download_hw_file_by_enrolled_student(self):
        sc = self.scenario()
        _, fid, blob = self._hw_with_file(sc)
        st, data, hdrs = self.req("GET", f"/api/files/{fid}", token=sc.student)
        self.assertEqual(st, 200)
        self.assertEqual(data, blob)  # бинарный round-trip
        self.assertEqual(hdrs["content-type"], "image/png")
        self.assertEqual(hdrs["content-length"], str(len(blob)))
        self.assertTrue(hdrs["content-disposition"].startswith("attachment; filename*=UTF-8''"))

    def test_download_hw_file_by_tutor(self):
        sc = self.scenario()
        _, fid, blob = self._hw_with_file(sc)
        st, data, _ = self.req("GET", f"/api/files/{fid}", token=sc.tutor)
        self.assertEqual(st, 200)
        self.assertEqual(data, blob)

    def test_download_hw_file_by_other_enrolled_student(self):
        sc = self.scenario()
        _, fid, blob = self._hw_with_file(sc)
        other, _ = self.register("student")
        self.join(other, sc.code)
        st, data, _ = self.req("GET", f"/api/files/{fid}", token=other)
        self.assertEqual(st, 200)
        self.assertEqual(data, blob)

    def test_download_hw_file_via_query_token(self):
        sc = self.scenario()
        _, fid, blob = self._hw_with_file(sc)
        st, data, _ = self.req("GET", f"/api/files/{fid}?token={sc.student}")
        self.assertEqual(st, 200)
        self.assertEqual(data, blob)

    def test_download_denied_for_outsider(self):
        sc = self.scenario()
        _, fid, _ = self._hw_with_file(sc)
        outsider, _ = self.register("student")  # не подключён к курсу
        self.err("GET", f"/api/files/{fid}", 403, token=outsider)
        other_tutor, _ = self.register("tutor")
        self.err("GET", f"/api/files/{fid}", 403, token=other_tutor)

    def test_download_anonymous_and_bad_token(self):
        sc = self.scenario()
        _, fid, _ = self._hw_with_file(sc)
        self.err("GET", f"/api/files/{fid}", 401)
        self.err("GET", f"/api/files/{fid}", 401, token="bad-token-123")
        self.err("GET", f"/api/files/{fid}?token=bad-token-123", 401)

    def test_download_missing_file(self):
        sc = self.scenario()
        self.err("GET", "/api/files/nonexistent", 404, token=sc.tutor)

    def test_submission_file_permissions(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        blob = b"student work \x00\x01\x02"
        self.submit(sc, hid, "ответ", addFiles=[{"name": "работа.bin",
                                                "mime": "application/octet-stream", "data": _b64(blob)}])
        sub = self.get_sub(sc.student, hid, sc.student_id)
        fid = sub["files"][0]["id"]
        # автор и репетитор курса — могут
        for token in (sc.student, sc.tutor):
            st, data, _ = self.req("GET", f"/api/files/{fid}", token=token)
            self.assertEqual(st, 200)
            self.assertEqual(data, blob)
        # другой подключённый ученик — не может (файл сдачи приватен)
        other, _ = self.register("student")
        self.join(other, sc.code)
        self.err("GET", f"/api/files/{fid}", 403, token=other)
        # аноним — 401
        self.err("GET", f"/api/files/{fid}", 401)

    def test_question_file_download(self):
        sc = self.scenario()
        blob = b"\x89PNG question"
        hid = self.mk_hw(sc, title="Тест", desc="", kind="test", questions=[
            {"text": "q", "files": [{"name": "условие.png", "mime": "image/png", "data": _b64(blob)}]}])
        hw = self.find(self.state(sc.student)["db"]["homeworks"], id=hid)
        fid = hw["questions"][0]["files"][0]["id"]
        st, data, _ = self.req("GET", f"/api/files/{fid}", token=sc.student)
        self.assertEqual(st, 200)
        self.assertEqual(data, blob)
        outsider, _ = self.register("student")
        self.err("GET", f"/api/files/{fid}", 403, token=outsider)

    def test_remove_own_file_only(self):
        sc = self.scenario()
        hid = self.mk_hw(sc, allowEdit="always")
        self.submit(sc, hid, "v1", addFiles=[{"name": "мой.txt", "data": _b64(b"mine")}])
        sub = self.get_sub(sc.student, hid, sc.student_id)
        fid = sub["files"][0]["id"]
        # removeFileIds с чужим uploader_id не удаляет (проверяем через повторную сдачу:
        # файл остаётся, если попытаться удалить его «чужой» сдачей невозможно —
        # здесь проверяем, что свое удаление работает, а файл hw не трогается)
        hid2, hw_fid, _ = self._hw_with_file(sc)
        self.submit(sc, hid, "v2", removeFileIds=[hw_fid])
        after = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual([f["id"] for f in after["files"]], [fid])  # hw-файл не удалён
        self.submit(sc, hid, "v3", removeFileIds=[fid])
        after = self.get_sub(sc.student, hid, sc.student_id)
        self.assertEqual(after["files"], [])


# ---------------------------------------------------------------------------
# Уведомления: прочтение, напоминания о занятиях
# ---------------------------------------------------------------------------
class TestNotifications(ApiTestCase):

    def test_read_one(self):
        sc = self.scenario()
        ns = self.notifs(sc.student)
        self.assertGreaterEqual(len(ns), 2)  # welcome + подключение
        target = ns[0]["id"]
        self.assertEqual(self.ok("POST", "/api/notifications/read", {"id": target}, sc.student), {"ok": True})
        after = self.notifs(sc.student)
        self.assertTrue(self.find(after, id=target)["read"])
        self.assertTrue(any(not n["read"] for n in after))

    def test_read_all(self):
        sc = self.scenario()
        self.ok("POST", "/api/notifications/read", {"all": True}, sc.student)
        self.assertTrue(all(n["read"] for n in self.notifs(sc.student)))
        # у репетитора свои уведомления не тронуты
        self.assertTrue(any(not n["read"] for n in self.notifs(sc.tutor)))

    def test_cannot_read_foreign_notification(self):
        sc = self.scenario()
        foreign = self.notifs(sc.tutor)[0]["id"]
        self.ok("POST", "/api/notifications/read", {"id": foreign}, sc.student)
        self.assertFalse(self.find(self.notifs(sc.tutor), id=foreign)["read"])

    def test_read_requires_auth(self):
        self.err("POST", "/api/notifications/read", 401, {"all": True})

    def _reminders(self, token):
        return [n for n in self.notifs(token) if n["text"].startswith("Скоро занятие")]

    def _lesson_in(self, sc, minutes, topic):
        """Урок через minutes минут, назначенный «давно» (пороги не пропущены)."""
        t = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
        self.mk_lesson(sc, date=t.date().isoformat(), time_=t.strftime("%H:%M"), topic=topic)
        c = sqlite3.connect(self.db_path)
        c.execute("UPDATE lessons SET scheduled_at=0 WHERE topic=?", (topic,))
        c.commit()
        c.close()

    def test_lesson_reminder_once_per_threshold(self):
        sc = self.scenario()
        self._lesson_in(sc, 150, "СкороУрок")
        self._lesson_in(sc, -120, "ПрошедшийУрок")
        st = self.state(sc.student)
        for token in (sc.student, sc.tutor):
            texts = [n["text"] for n in self._reminders(token)]
            self.assertEqual(len(texts), 1)
            self.assertIn("через 3 часа", texts[0])
        self.assertTrue(self.find(st["db"]["lessons"], topic="СкороУрок")["reminded"])
        self.assertFalse(self.find(st["db"]["lessons"], topic="ПрошедшийУрок")["reminded"])
        self.state(sc.student)
        self.assertEqual(len(self._reminders(sc.student)), 1)

    def test_passed_threshold_skipped_for_new_lesson(self):
        sc = self.scenario()
        t = datetime.datetime.now() + datetime.timedelta(hours=2)
        self.mk_lesson(sc, date=t.date().isoformat(), time_=t.strftime("%H:%M"), topic="Поздний")
        self.state(sc.student)
        self.assertEqual(self._reminders(sc.student), [])

    def test_silent_create_edit_status_delete(self):
        sc = self.scenario()
        before = len(self.notifs(sc.student))
        day = _future_date(5)
        lid = self.ok("POST", "/api/lessons", {"courseId": sc.course, "studentId": sc.student_id,
                      "date": day, "time": "10:00", "topic": "Тсс", "silent": True}, sc.tutor)["id"]
        self.ok("POST", "/api/lessons/edit", {"id": lid, "date": day, "time": "11:00",
                "topic": "Тсс", "silent": True}, sc.tutor)
        self.ok("POST", "/api/lessons/status", {"id": lid, "status": "cancelled", "silent": True}, sc.tutor)
        self.ok("DELETE", f"/api/lessons/{lid}?silent=1", token=sc.tutor)
        self.assertEqual(len(self.notifs(sc.student)), before)

    def test_reminder_settings(self):
        sc = self.scenario()
        self.assertEqual(self.me(sc.student)["remindHours"], [3, 1])
        self.ok("POST", "/api/reminders", {"hours": []}, sc.student)
        self.assertEqual(self.me(sc.student)["remindHours"], [])
        self._lesson_in(sc, 40, "Тихий")
        self.state(sc.student)
        self.assertEqual(self._reminders(sc.student), [])
        self.assertEqual(len(self._reminders(sc.tutor)), 1)
        self.err("POST", "/api/reminders", 400, {"hours": [5]}, sc.student)

    def test_far_lesson_not_reminded(self):
        sc = self.scenario()
        self.mk_lesson(sc, date=_future_date(10), topic="Далёкое")
        st = self.state(sc.student)
        self.assertFalse(self.find(st["db"]["lessons"], topic="Далёкое")["reminded"])
        self.assertFalse(any("Далёкое" in n["text"] for n in st["db"]["notifications"]
                             if n["text"].startswith("Скоро занятие")))


# ---------------------------------------------------------------------------
# Отключение ученика от курса
# ---------------------------------------------------------------------------
class TestRemoveStudent(ApiTestCase):

    def test_remove_student_cleans_data(self):
        sc = self.scenario()
        self.mk_lesson(sc)
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "ответ")
        self.assertEqual(self.ok("POST", "/api/remove-student",
                                 {"courseId": sc.course, "studentId": sc.student_id}, sc.tutor), {"ok": True})
        db = self.state(sc.student)["db"]
        self.assertIsNone(self.find(db["enrollments"], courseId=sc.course, studentId=sc.student_id))
        self.assertEqual([l for l in db["lessons"] if l["courseId"] == sc.course], [])
        self.assertEqual([s for s in db["submissions"] if s["studentId"] == sc.student_id], [])
        # само ДЗ остаётся у курса (видит репетитор; отключённый ученик больше
        # не видит курс и его ДЗ — /api/state фильтруется по правам)
        self.assertIsNone(self.find(db["homeworks"], id=hid))
        self.assertIsNotNone(self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid))
        self.assertTrue(self.has_notif(sc.student, kind="info", contains="Вы отключены от курса"))
        # сдача больше невозможна
        self.err("POST", "/api/submissions", 403, {"hwId": hid, "text": "ещё ответ"}, sc.student)

    def test_remove_student_permissions(self):
        sc = self.scenario()
        other, _ = self.register("tutor")
        body = {"courseId": sc.course, "studentId": sc.student_id}
        self.err("POST", "/api/remove-student", 403, body, other)
        self.err("POST", "/api/remove-student", 403, body, sc.student)
        self.err("POST", "/api/remove-student", 401, body)


# ---------------------------------------------------------------------------
# Миграция из браузерной версии (legacy)
# ---------------------------------------------------------------------------
class TestMigrate(ApiTestCase):

    def test_migrate_flow(self):
        # ВАЖНО: миграция работает только на пустной БД — этот класс не регистрирует
        # пользователей до миграции, весь сценарий в одном тесте.
        future = _future_date(30)
        payload = {
            "users": [
                {"id": "u_tutor", "name": "Старый Репетитор", "email": "old@tutor.ru",
                 "pass": _legacy_hash("oldpass1"), "role": "tutor", "createdAt": 1701111100000},
                {"id": "u_stud", "name": "Старый Ученик", "email": "old@stud.ru",
                 "pass": _legacy_hash("oldpass2"), "role": "student", "createdAt": 1701111100000},
            ],
            "courses": [{"id": "c1", "tutorId": "u_tutor", "title": "Старый курс", "subject": "Физика",
                         "desc": "описание", "code": "OLD123", "createdAt": 1701111100000}],
            "enrollments": [{"id": "e1", "courseId": "c1", "studentId": "u_stud", "joinedAt": 1701111100000}],
            "lessons": [{"id": "l1", "courseId": "c1", "studentId": "u_stud", "date": future,
                         "time": "17:00", "duration": 60, "topic": "Старое занятие", "reminded": True}],
            "homeworks": [{"id": "h1", "courseId": "c1", "title": "Старое ДЗ", "desc": "задание",
                           "due": future + "T20:00", "studentId": None, "createdAt": 1701111100000}],
            "submissions": [{"id": "s1", "hwId": "h1", "studentId": "u_stud", "text": "старый ответ",
                             "submittedAt": 1701111100000, "grade": None, "comment": "", "gradedAt": None}],
            "notifications": [{"id": "n1", "userId": "u_stud", "text": "старое уведомление",
                               "kind": "info", "read": False, "createdAt": 1701111100000,
                               "link": {"courseId": "c1", "tab": "hw"}}],
        }
        res = self.ok("POST", "/api/migrate", payload)
        self.assertEqual(res, {"ok": True, "migrated": True})

        # вход со старыми паролями (legacy-хеш принимается и обновляется)
        tutor_token = self.login("old@tutor.ru", "oldpass1")
        stud_token = self.login("old@stud.ru", "oldpass2")
        self.assertEqual(self.me(tutor_token)["id"], "u_tutor")
        self.assertEqual(self.me(stud_token)["id"], "u_stud")
        # повторный вход после обновления хеша тоже работает
        self.login("old@tutor.ru", "oldpass1")
        self.login("old@stud.ru", "oldpass2")

        # данные перенесены и видны через API
        db = self.state(stud_token)["db"]
        self.assertIsNotNone(self.find(db["courses"], id="c1", code="OLD123"))
        self.assertIsNotNone(self.find(db["enrollments"], id="e1"))
        lesson = self.find(db["lessons"], id="l1")
        self.assertEqual(lesson["topic"], "Старое занятие")
        self.assertTrue(lesson["reminded"])
        hw = self.find(db["homeworks"], id="h1")
        self.assertEqual(hw["kind"], "text")
        self.assertEqual(hw["allowEdit"], "until_grade")
        sub = self.find(db["submissions"], id="s1")
        self.assertEqual(sub["text"], "старый ответ")
        # у мигрированной сдачи без версий история синтезируется из текущих полей
        self.assertEqual(len(sub["versions"]), 1)
        self.assertEqual(sub["versions"][0]["text"], "старый ответ")
        self.assertIsNotNone(self.find(db["notifications"], id="n1"))

        # правка мигрированной сдачи создаёт базовую версию + новую
        self.ok("POST", "/api/submissions", {"hwId": "h1", "text": "новый ответ"}, stud_token)
        sub2 = self.find(self.state(stud_token)["db"]["submissions"], id="s1")
        self.assertEqual(len(sub2["versions"]), 2)
        self.assertEqual(sub2["versions"][0]["text"], "старый ответ")
        self.assertEqual(sub2["versions"][1]["text"], "новый ответ")

        # повторная миграция пропускается (База уже не пуста)
        res2 = self.ok("POST", "/api/migrate", payload)
        self.assertEqual(res2, {"ok": True, "skipped": True})
        # и после регистрации нового пользователя — тоже
        self.register("tutor")
        res3 = self.ok("POST", "/api/migrate", payload)
        self.assertEqual(res3, {"ok": True, "skipped": True})


if __name__ == "__main__":
    unittest.main()
