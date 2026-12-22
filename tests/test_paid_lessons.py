#!/usr/bin/env python3
"""Тесты оплаченных занятий на связи репетитор↔ученик (POST /api/students/paid).

Переиспользует harness test_api.ApiTestCase (свой server.py на свободном порту,
временная БД). Счётчик хранится в teacher_links.paid/paid_alerts; остаток =
paid − пройденные занятия ученика во ВСЕХ курсах репетитора. Покрывает:
установку/изменение/сброс paid, права и валидацию, агрегацию по курсам,
уведомления при остатке 3, 1 и <=0 (однократно на связь, сброс при изменении
paid), мягкую миграцию старой БД (сумма enrollments.paid по курсам репетитора).

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import datetime
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest

from test_api import ApiTestCase, SERVER_PY, _free_port, _future_date, _http

from kafedra.db import init_db


def _past_date(days=1):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


class TestPaid(ApiTestCase):

    def _sc(self, n_courses=1):
        """Репетитор + ученик, связь по коду репетитора + n курсов с подключением."""
        tutor, _ = self.register("tutor")
        student, _ = self.register("student")
        tutor_id, student_id = self.me(tutor)["id"], self.me(student)["id"]
        self.ok("POST", "/api/join", {"code": self.me(tutor)["tutorCode"]}, student)
        courses, codes = [], []
        for i in range(n_courses):
            cid, code = self.mk_course(tutor, title=f"Курс {i}")
            self.join(student, code)
            courses.append(cid)
            codes.append(code)
        return types.SimpleNamespace(
            tutor=tutor, student=student, tutor_id=tutor_id, student_id=student_id,
            course=courses[0], courses=courses, code=codes[0])

    def _link(self, token, sc):
        return self.find(self.state(token)["db"]["links"],
                         tutorId=sc.tutor_id, studentId=sc.student_id)

    def _set(self, sc, paid, token=None):
        return self.ok("POST", "/api/students/paid",
                       {"studentId": sc.student_id, "paid": paid}, token or sc.tutor)

    def _past_lesson(self, sc, days_ago=1, status=None, course=None):
        lid = self.mk_lesson(sc, date=_past_date(days_ago), time_="10:00",
                             courseId=course or sc.course)["id"]
        if status:
            self.ok("POST", "/api/lessons/status", {"id": lid, "status": status}, sc.tutor)
        return lid

    def _paid_notifs(self, token, contains=None):
        return [n for n in self.notifs(token)
                if n["kind"] == "paid" and (contains is None or contains in n["text"])]

    # ---------- установка / изменение / сброс ----------
    def test_default_paid_none(self):
        sc = self._sc()
        for tok in (sc.tutor, sc.student):
            link = self._link(tok, sc)
            self.assertIsNone(link["paid"])
            self.assertIsNone(link["remaining"])

    def test_set_paid_visible_to_both(self):
        sc = self._sc()
        d = self._set(sc, 10)
        self.assertTrue(d["ok"])
        self.assertEqual(d["paid"], 10)
        for tok in (sc.tutor, sc.student):
            link = self._link(tok, sc)
            self.assertEqual(link["paid"], 10)
            self.assertEqual(link["remaining"], 10)

    def test_change_and_reset(self):
        sc = self._sc()
        self._set(sc, 10)
        self._set(sc, 4)
        self.assertEqual(self._link(sc.student, sc)["remaining"], 4)
        d = self._set(sc, None)
        self.assertIsNone(d["paid"])
        link = self._link(sc.tutor, sc)
        self.assertIsNone(link["paid"])
        self.assertIsNone(link["remaining"])

    def test_zero_allowed(self):
        sc = self._sc()
        self._set(sc, 0)
        link = self._link(sc.student, sc)
        self.assertEqual(link["paid"], 0)
        self.assertEqual(link["remaining"], 0)

    def test_enrollments_without_paid(self):
        sc = self._sc()
        self._set(sc, 10)
        for tok in (sc.tutor, sc.student):
            en = self.find(self.state(tok)["db"]["enrollments"],
                           courseId=sc.course, studentId=sc.student_id)
            self.assertIsNotNone(en)
            self.assertNotIn("paid", en)
            self.assertNotIn("remaining", en)

    # ---------- права и валидация ----------
    def test_student_forbidden(self):
        sc = self._sc()
        self.err("POST", "/api/students/paid", 403,
                 {"studentId": sc.student_id, "paid": 5}, token=sc.student)
        self.assertIsNone(self._link(sc.tutor, sc)["paid"])

    def test_foreign_tutor_no_link_404(self):
        sc = self._sc()
        other, _ = self.register("tutor")
        self.err("POST", "/api/students/paid", 404,
                 {"studentId": sc.student_id, "paid": 5}, token=other)
        self.assertIsNone(self._link(sc.tutor, sc)["paid"])

    def test_unlinked_student_404(self):
        sc = self._sc()
        stranger, _ = self.register("student")
        sid = self.me(stranger)["id"]
        self.err("POST", "/api/students/paid", 404,
                 {"studentId": sid, "paid": 5}, token=sc.tutor)

    def test_unauthorized_401(self):
        sc = self._sc()
        self.err("POST", "/api/students/paid", 401,
                 {"studentId": sc.student_id, "paid": 5})

    def test_invalid_paid_400(self):
        sc = self._sc()
        for bad in (-1, "abc", 2.5, True, [5], {"n": 5}, ""):
            self.err("POST", "/api/students/paid", 400,
                     {"studentId": sc.student_id, "paid": bad}, token=sc.tutor)
        self.assertIsNone(self._link(sc.tutor, sc)["paid"])

    # ---------- динамический remaining ----------
    def test_remaining_decreases_after_past_lessons(self):
        sc = self._sc()
        self._set(sc, 5)
        self._past_lesson(sc, days_ago=2)
        self.assertEqual(self._link(sc.student, sc)["remaining"], 4)
        self._past_lesson(sc, days_ago=1)
        link = self._link(sc.tutor, sc)
        self.assertEqual(link["paid"], 5)
        self.assertEqual(link["remaining"], 3)

    def test_remaining_aggregates_two_courses(self):
        sc = self._sc(n_courses=2)
        self._set(sc, 5)
        self._past_lesson(sc, days_ago=2, course=sc.courses[0])
        self._past_lesson(sc, days_ago=1, course=sc.courses[1])
        # занятия обоих курсов вычитаются из одного paid связи
        self.assertEqual(self._link(sc.student, sc)["remaining"], 3)
        self._past_lesson(sc, days_ago=1, course=sc.courses[1])
        self.assertEqual(self._link(sc.tutor, sc)["remaining"], 2)

    def test_other_tutor_course_not_counted(self):
        sc = self._sc()
        self._set(sc, 5)
        other, _ = self.register("tutor")
        ocid, ocode = self.mk_course(other, title="Чужой курс")
        self.join(sc.student, ocode)
        osc = types.SimpleNamespace(course=ocid, student_id=sc.student_id, tutor=other)
        self._past_lesson(osc, days_ago=1)
        self.assertEqual(self._link(sc.student, sc)["remaining"], 5)

    def test_future_lessons_not_counted(self):
        sc = self._sc()
        self._set(sc, 5)
        self.mk_lesson(sc, date=_future_date(3), time_="17:00")
        self.mk_lesson(sc, date=_future_date(10), time_="17:00")
        self.assertEqual(self._link(sc.student, sc)["remaining"], 5)

    def test_cancelled_rescheduled_not_counted(self):
        sc = self._sc()
        self._set(sc, 5)
        lid1 = self._past_lesson(sc, days_ago=3, status="cancelled")
        lid2 = self._past_lesson(sc, days_ago=2, status="rescheduled")
        self._past_lesson(sc, days_ago=1)
        self.assertEqual(self._link(sc.student, sc)["remaining"], 4)
        # снятие отметки возвращает занятие в подсчёт
        self.ok("POST", "/api/lessons/status", {"id": lid1, "status": None}, sc.tutor)
        self.ok("POST", "/api/lessons/status", {"id": lid2, "status": ""}, sc.tutor)
        self.assertEqual(self._link(sc.tutor, sc)["remaining"], 2)

    def test_other_student_lessons_not_counted(self):
        sc = self._sc()
        self._set(sc, 5)
        other, _ = self.register("student")
        self.join(other, sc.code)
        oid = self.me(other)["id"]
        self.ok("POST", "/api/lessons", {"courseId": sc.course, "studentId": oid,
                                         "date": _past_date(1), "time": "10:00", "topic": "Чужое"}, sc.tutor)
        self.assertEqual(self._link(sc.student, sc)["remaining"], 5)

    def test_negative_remaining_allowed(self):
        sc = self._sc()
        self._set(sc, 1)
        self._past_lesson(sc, days_ago=2)
        self._past_lesson(sc, days_ago=1)
        self.assertEqual(self._link(sc.student, sc)["remaining"], -1)

    # ---------- уведомления при остатке 3, 1 и 0 ----------
    def test_alerts_at_3_and_1_once(self):
        sc = self._sc()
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
        # остаток 0 — порог «закончились» однократно обоим
        self._past_lesson(sc, days_ago=1)
        self.state(sc.tutor)
        self.assertEqual(len(self._paid_notifs(sc.tutor, "закончились")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "закончились")), 1)
        self.state(sc.student)
        self.assertEqual(len(self._paid_notifs(sc.tutor)), 3)
        self.assertEqual(len(self._paid_notifs(sc.student)), 3)

    def test_alerts_skip_threshold_when_jumped_over(self):
        sc = self._sc()
        self._set(sc, 5)
        for d in (4, 3, 2, 1):
            self._past_lesson(sc, days_ago=d)
        self.state(sc.tutor)  # сразу remaining 1 — порог 3 не наступал
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 3")), 0)
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 1")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 1")), 1)

    def test_alerts_reset_on_topup(self):
        sc = self._sc()
        self._set(sc, 5)
        for d in (4, 3, 2, 1):
            self._past_lesson(sc, days_ago=d)
        self.state(sc.tutor)  # remaining 1, порог 1 выслан
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 1")), 1)
        self._set(sc, 10)  # пополнение → сброс порогов (остаток 6)
        for _ in range(3):
            self._past_lesson(sc, days_ago=1)  # remaining 3 снова
        self.state(sc.student)
        self.assertEqual(len(self._paid_notifs(sc.tutor, "осталось 3")), 1)
        self.assertEqual(len(self._paid_notifs(sc.student, "Осталось 3")), 1)

    def test_no_alerts_when_paid_none(self):
        sc = self._sc()
        for d in (3, 2, 1):
            self._past_lesson(sc, days_ago=d)
        self.state(sc.tutor)
        self.state(sc.student)
        self.assertEqual(self._paid_notifs(sc.tutor), [])
        self.assertEqual(self._paid_notifs(sc.student), [])

    def test_alert_link_students_tab(self):
        sc = self._sc()
        self._set(sc, 4)
        self._past_lesson(sc, days_ago=1)
        self.state(sc.tutor)
        nt = self._paid_notifs(sc.tutor, "осталось 3")[0]
        self.assertEqual(nt["link"], {"tab": "students"})
        ns = self._paid_notifs(sc.student, "Осталось 3")[0]
        self.assertIsNone(ns["link"])


# старая схема: enrollments уже с paid/paid_alerts, teacher_links ещё без них
OLD_TABLES = """
CREATE TABLE users(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  pass TEXT NOT NULL, role TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE courses(
  id TEXT PRIMARY KEY, tutor_id TEXT NOT NULL, title TEXT NOT NULL,
  subject TEXT NOT NULL, descr TEXT NOT NULL DEFAULT '', code TEXT UNIQUE NOT NULL,
  created_at INTEGER NOT NULL);
CREATE TABLE enrollments(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  joined_at INTEGER NOT NULL, paid INTEGER, paid_alerts TEXT,
  UNIQUE(course_id, student_id));
CREATE TABLE teacher_links(
  id TEXT PRIMARY KEY, tutor_id TEXT NOT NULL, student_id TEXT NOT NULL,
  created_at INTEGER NOT NULL, UNIQUE(tutor_id, student_id));
"""


class TestPaidMigration(unittest.TestCase):
    """Мягкая миграция: link.paid = сумма enrollments.paid по курсам репетитора."""

    def _old_db(self):
        fd, path = tempfile.mkstemp(suffix=".db", prefix="kafedra_old_paid_")
        os.close(fd)
        c = sqlite3.connect(path)
        c.executescript(OLD_TABLES)
        t = 1701111100000
        for uid_, role in (("t1", "tutor"), ("t2", "tutor"), ("s1", "student"), ("s2", "student")):
            c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                      (uid_, uid_, f"{uid_}@old.ru", "x", role, t))
        for cid, tutor in (("c1", "t1"), ("c2", "t1"), ("c3", "t2")):
            c.execute("INSERT INTO courses VALUES(?,?,?,?,?,?,?)",
                      (cid, tutor, cid, "Другое", "", cid, t))
        # paid по двум курсам t1 (3+4), чужой курс t2 (100), всё NULL у s2
        for eid, cid, sid, paid in (("e1", "c1", "s1", 3), ("e2", "c2", "s1", 4),
                                    ("e3", "c3", "s1", 100), ("e4", "c1", "s2", None)):
            c.execute("INSERT INTO enrollments VALUES(?,?,?,?,?,?)", (eid, cid, sid, t, paid, None))
        for lid, tutor, sid in (("l1", "t1", "s1"), ("l2", "t1", "s2"), ("l3", "t2", "s1")):
            c.execute("INSERT INTO teacher_links VALUES(?,?,?,?)", (lid, tutor, sid, t))
        c.commit()
        c.close()
        return path

    def _cleanup(self, path):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(path + suffix)
            except FileNotFoundError:
                pass

    def _links(self, path):
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        try:
            return {r["id"]: r for r in c.execute("SELECT * FROM teacher_links")}
        finally:
            c.close()

    def test_init_db_sums_per_tutor_and_idempotent(self):
        path = self._old_db()
        try:
            init_db(path)
            init_db(path)  # идемпотентно: не пересуммировать
            links = self._links(path)
            self.assertEqual(links["l1"]["paid"], 7)   # 3 + 4 по курсам t1
            self.assertIsNone(links["l2"]["paid"])     # все NULL → NULL
            self.assertEqual(links["l3"]["paid"], 100) # только курсы своего репетитора
            for r in links.values():
                self.assertIsNone(r["paid_alerts"])
            # маркер: изменённый paid не перетирается повторной миграцией
            c = sqlite3.connect(path)
            c.execute("UPDATE teacher_links SET paid=50 WHERE id='l1'")
            c.commit()
            c.close()
            init_db(path)
            self.assertEqual(self._links(path)["l1"]["paid"], 50)
            # старые колонки enrollments не чищены (dormant)
            c = sqlite3.connect(path)
            try:
                vals = [r[0] for r in c.execute("SELECT paid FROM enrollments ORDER BY id")]
                self.assertEqual(vals, [3, 4, 100, None])
            finally:
                c.close()
        finally:
            self._cleanup(path)

    def test_http_server_on_migrated_db(self):
        """Сервер поднимается на старой БД; paid работает через HTTP по связи."""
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
            code = ok("GET", "/api/state", token=tutor)["me"]["tutorCode"]
            ok("POST", "/api/join", {"code": code}, student)
            sid = ok("GET", "/api/state", token=student)["me"]["id"]
            ok("POST", "/api/students/paid", {"studentId": sid, "paid": 7}, tutor)
            link = next(l for l in ok("GET", "/api/state", token=student)["db"]["links"]
                        if l["studentId"] == sid)
            self.assertEqual(link["paid"], 7)
            self.assertEqual(link["remaining"], 7)
            # старые строки мигрированы и не тронуты HTTP-работой
            links = self._links(path)
            self.assertEqual(links["l1"]["paid"], 7)
            self.assertIsNone(links["l2"]["paid"])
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