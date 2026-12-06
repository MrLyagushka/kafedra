#!/usr/bin/env python3
"""Тесты этапа 3: оплаченные занятия ученика (POST /api/students/paid).

Переиспользует harness test_api.ApiTestCase (свой server.py на свободном порту,
временная БД). Покрывает: установку/изменение/сброс paid, права и валидацию,
динамический remaining (прошедшие занятия без отметки status), уведомления
ровно при остатке 3 и 1 (однократно, сброс порогов при пополнении),
мягкую миграцию старой БД.

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import datetime
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

from test_api import ApiTestCase, SERVER_PY, _free_port, _future_date, _http

from kafedra.db import init_db


def _past_date(days=1):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


class TestPaid(ApiTestCase):

    def _en(self, token, sc):
        return next(e for e in self.state(token)["db"]["enrollments"]
                    if e["courseId"] == sc.course and e["studentId"] == sc.student_id)

    def _set(self, sc, paid, token=None):
        return self.ok("POST", "/api/students/paid",
                       {"courseId": sc.course, "studentId": sc.student_id, "paid": paid},
                       token or sc.tutor)

    def _past_lesson(self, sc, days_ago=1, status=None):
        lid = self.mk_lesson(sc, date=_past_date(days_ago), time_="10:00")["id"]
        if status:
            self.ok("POST", "/api/lessons/status", {"id": lid, "status": status}, sc.tutor)
        return lid

    def _paid_notifs(self, token, contains=None):
        return [n for n in self.notifs(token)
                if n["kind"] == "paid" and (contains is None or contains in n["text"])]

    # ---------- установка / изменение / сброс ----------
    def test_default_paid_none(self):
        sc = self.scenario()
        for tok in (sc.tutor, sc.student):
            en = self._en(tok, sc)
            self.assertIsNone(en["paid"])
            self.assertIsNone(en["remaining"])

    def test_set_paid_visible_to_both(self):
        sc = self.scenario()
        d = self._set(sc, 10)
        self.assertTrue(d["ok"])
        self.assertEqual(d["paid"], 10)
        for tok in (sc.tutor, sc.student):
            en = self._en(tok, sc)
            self.assertEqual(en["paid"], 10)
            self.assertEqual(en["remaining"], 10)

    def test_change_and_reset(self):
        sc = self.scenario()
        self._set(sc, 10)
        self._set(sc, 4)
        self.assertEqual(self._en(sc.student, sc)["remaining"], 4)
        d = self._set(sc, None)
        self.assertIsNone(d["paid"])
        en = self._en(sc.tutor, sc)
        self.assertIsNone(en["paid"])
        self.assertIsNone(en["remaining"])

    def test_zero_allowed(self):
        sc = self.scenario()
        self._set(sc, 0)
        en = self._en(sc.student, sc)
        self.assertEqual(en["paid"], 0)
        self.assertEqual(en["remaining"], 0)

    # ---------- права и валидация ----------
    def test_student_forbidden(self):
        sc = self.scenario()
        self.err("POST", "/api/students/paid", 403,
                 {"courseId": sc.course, "studentId": sc.student_id, "paid": 5}, token=sc.student)
        self.assertIsNone(self._en(sc.tutor, sc)["paid"])

    def test_foreign_tutor_forbidden(self):
        sc = self.scenario()
        other, _ = self.register("tutor")
        self.err("POST", "/api/students/paid", 403,
                 {"courseId": sc.course, "studentId": sc.student_id, "paid": 5}, token=other)

    def test_missing_course_404(self):
        sc = self.scenario()
        self.err("POST", "/api/students/paid", 404,
                 {"courseId": "no-such-course", "studentId": sc.student_id, "paid": 5}, token=sc.tutor)

    def test_not_enrolled_student_404(self):
        sc = self.scenario()
        stranger, _ = self.register("student")
        sid = self.me(stranger)["id"]
        self.err("POST", "/api/students/paid", 404,
                 {"courseId": sc.course, "studentId": sid, "paid": 5}, token=sc.tutor)

    def test_unauthorized_401(self):
        sc = self.scenario()
        self.err("POST", "/api/students/paid", 401,
                 {"courseId": sc.course, "studentId": sc.student_id, "paid": 5})

    def test_invalid_paid_400(self):
        sc = self.scenario()
        for bad in (-1, "abc", 2.5, True, [5], {"n": 5}, ""):
            self.err("POST", "/api/students/paid", 400,
                     {"courseId": sc.course, "studentId": sc.student_id, "paid": bad}, token=sc.tutor)
        self.assertIsNone(self._en(sc.tutor, sc)["paid"])

    # ---------- динамический remaining ----------
    def test_remaining_decreases_after_past_lessons(self):
        sc = self.scenario()
        self._set(sc, 5)
        self._past_lesson(sc, days_ago=2)
        self.assertEqual(self._en(sc.student, sc)["remaining"], 4)
        self._past_lesson(sc, days_ago=1)
        en = self._en(sc.tutor, sc)
        self.assertEqual(en["paid"], 5)
        self.assertEqual(en["remaining"], 3)

    def test_future_lessons_not_counted(self):
        sc = self.scenario()
        self._set(sc, 5)
        self.mk_lesson(sc, date=_future_date(3), time_="17:00")
        self.mk_lesson(sc, date=_future_date(10), time_="17:00")
        self.assertEqual(self._en(sc.student, sc)["remaining"], 5)

    def test_cancelled_rescheduled_not_counted(self):
        sc = self.scenario()
        self._set(sc, 5)
        lid1 = self._past_lesson(sc, days_ago=3, status="cancelled")
        lid2 = self._past_lesson(sc, days_ago=2, status="rescheduled")
        self._past_lesson(sc, days_ago=1)
        self.assertEqual(self._en(sc.student, sc)["remaining"], 4)
        # снятие отметки возвращает занятие в подсчёт
        self.ok("POST", "/api/lessons/status", {"id": lid1, "status": None}, sc.tutor)
        self.ok("POST", "/api/lessons/status", {"id": lid2, "status": ""}, sc.tutor)
        self.assertEqual(self._en(sc.tutor, sc)["remaining"], 2)

    def test_other_student_lessons_not_counted(self):
        sc = self.scenario()
        self._set(sc, 5)
        other, _ = self.register("student")
        self.join(other, sc.code)
        oid = self.me(other)["id"]
        self.ok("POST", "/api/lessons", {"courseId": sc.course, "studentId": oid,
                                         "date": _past_date(1), "time": "10:00", "topic": "Чужое"}, sc.tutor)
        self.assertEqual(self._en(sc.student, sc)["remaining"], 5)

    def test_negative_remaining_allowed(self):
        sc = self.scenario()
        self._set(sc, 1)
        self._past_lesson(sc, days_ago=2)
        self._past_lesson(sc, days_ago=1)
        self.assertEqual(self._en(sc.student, sc)["remaining"], -1)

    # ---------- уведомления при остатке 3 и 1 ----------
    def test_alerts_at_3_and_1_once(self):
        sc = self.scenario()
        self._set(sc, 5)
        self._past_lesson(sc, days_ago=4)
        self._past_lesson(sc, days_ago=3)
        self.state(sc.tutor)  # remaining 3 → порог
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 3")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 3")), 1)
        # повторные опросы не дублируют
        self.state(sc.tutor)
        self.state(sc.student)
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 3")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 3")), 1)
        self._past_lesson(sc, days_ago=2)
        self._past_lesson(sc, days_ago=1)
        self.state(sc.student)  # remaining 1 → порог (опрос учеником шлёт обоим)
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 1")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 1")), 1)
        # остаток 0 — новых порогов нет
        self._past_lesson(sc, days_ago=1)
        self.state(sc.tutor)
        self.assertEqual(len(self._paid_notifs(sc.tutor)), 2)
        self.assertEqual(len(self._paid_notifs(sc.student)), 2)

    def test_alerts_skip_threshold_when_jumped_over(self):
        sc = self.scenario()
        self._set(sc, 5)
        for d in (4, 3, 2, 1):
            self._past_lesson(sc, days_ago=d)
        self.state(sc.tutor)  # сразу remaining 1 — порог 3 не наступал
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 3")), 0)
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 1")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 1")), 1)

    def test_alerts_reset_on_topup(self):
        sc = self.scenario()
        self._set(sc, 5)
        for d in (4, 3, 2, 1):
            self._past_lesson(sc, days_ago=d)
        self.state(sc.tutor)  # remaining 1, порог 1 выслан
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 1")), 1)
        self._set(sc, 10)  # пополнение → сброс порогов (остаток 6)
        self._past_lesson(sc, days_ago=1)
        self._past_lesson(sc, days_ago=1)
        self._past_lesson(sc, days_ago=1)  # remaining 3 снова
        self.state(sc.student)
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 3")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 3")), 1)

    def test_no_alerts_when_paid_none(self):
        sc = self.scenario()
        for d in (3, 2, 1):
            self._past_lesson(sc, days_ago=d)
        self.state(sc.tutor)
        self.state(sc.student)
        self.assertEqual(self._paid_notifs(sc.tutor), [])
        self.assertEqual(self._paid_notifs(sc.student), [])

    def test_alert_link_points_to_course(self):
        sc = self.scenario()
        self._set(sc, 4)
        self._past_lesson(sc, days_ago=1)
        self.state(sc.tutor)
        n = self._paid_notifs(sc.student, "Осталось 3")[0]
        self.assertEqual(n["link"]["courseId"], sc.course)


# схема enrollments ДО появления колонок paid/paid_alerts
OLD_ENROLLMENTS = """
CREATE TABLE enrollments(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  joined_at INTEGER NOT NULL, UNIQUE(course_id, student_id));
"""


class TestPaidMigration(unittest.TestCase):
    """Мягкая миграция: paid/paid_alerts добавляются, старые строки не тронуты."""

    def _old_db(self):
        fd, path = tempfile.mkstemp(suffix=".db", prefix="kafedra_old_paid_")
        os.close(fd)
        c = sqlite3.connect(path)
        c.executescript(OLD_ENROLLMENTS)
        c.execute("INSERT INTO enrollments VALUES('olde1','c1','s1',1701111100000)")
        c.commit()
        c.close()
        return path

    def _cleanup(self, path):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(path + suffix)
            except FileNotFoundError:
                pass

    def test_init_db_adds_paid_keeps_old_rows(self):
        path = self._old_db()
        try:
            init_db(path)
            init_db(path)  # идемпотентно
            c = sqlite3.connect(path)
            c.row_factory = sqlite3.Row
            try:
                cols = [r[1] for r in c.execute("PRAGMA table_info(enrollments)")]
                self.assertIn("paid", cols)
                self.assertIn("paid_alerts", cols)
                r = c.execute("SELECT * FROM enrollments WHERE id='olde1'").fetchone()
                self.assertIsNone(r["paid"])
                self.assertIsNone(r["paid_alerts"])
                self.assertEqual(r["joined_at"], 1701111100000)
            finally:
                c.close()
        finally:
            self._cleanup(path)

    def test_http_server_on_migrated_db(self):
        """Сервер поднимается на старой БД; paid работает через HTTP."""
        path = self._old_db()
        port = _free_port()
        env = dict(os.environ, KAFEDRA_DB=path)
        proc = subprocess.Popen([sys.executable, SERVER_PY, "--port", str(port), "--host", "127.0.0.1"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    _, err = proc.communicate()
                    self.fail("server.py завершился: " + err.decode("utf-8", "replace"))
                try:
                    st, _, _ = _http(port, "GET", "/api/state")
                    if st == 401:
                        break
                except OSError:
                    pass
                time.sleep(0.05)
            else:
                self.fail("сервер не поднялся на мигрированной БД")

            def ok(method, p, body=None, token=None):
                st, data, _ = _http(port, method, p, body=body, token=token)
                self.assertEqual(st, 200, f"{method} {p} -> {st}: {data!r}")
                return data

            tutor = ok("POST", "/api/register", {"name": "Тест Репетиторов", "email": "t@oldpaid.ru", "pass": "secret123", "role": "tutor"})["token"]
            student = ok("POST", "/api/register", {"name": "Тест Учеников", "email": "s@oldpaid.ru", "pass": "secret123", "role": "student"})["token"]
            d = ok("POST", "/api/courses", {"title": "Курс"}, tutor)
            ok("POST", "/api/join", {"code": d["code"]}, student)
            sid = ok("GET", "/api/state", token=student)["me"]["id"]
            ok("POST", "/api/students/paid", {"courseId": d["courseId"], "studentId": sid, "paid": 7}, tutor)
            en = next(e for e in ok("GET", "/api/state", token=student)["db"]["enrollments"]
                      if e["courseId"] == d["courseId"])
            self.assertEqual(en["paid"], 7)
            self.assertEqual(en["remaining"], 7)
            # старая строка (чужой курс) не видна и не тронута миграцией
            self.assertNotIn("olde1", [e["id"] for e in ok("GET", "/api/state", token=tutor)["db"]["enrollments"]])
            c = sqlite3.connect(path)
            try:
                self.assertIsNone(c.execute("SELECT paid FROM enrollments WHERE id='olde1'").fetchone()[0])
            finally:
                c.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()
            proc.stderr.close()
            self._cleanup(path)


if __name__ == "__main__":
    unittest.main()
