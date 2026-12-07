#!/usr/bin/env python3
"""Тесты этапа 2: отметки занятия «Отменено»/«Перенесено» (POST /api/lessons/status).

Переиспользует harness test_api.ApiTestCase (свой server.py на свободном порту,
временная БД). Покрывает: установку/снятие статуса, права (ученик/чужой репетитор),
невалидный статус, наличие status в /api/state, мягкую миграцию старой БД.

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

from test_api import ApiTestCase, SERVER_PY, _free_port, _future_date, _http

from kafedra.db import init_db

# схема lessons ДО появления колонок series_* и status
OLD_LESSONS = """
CREATE TABLE lessons(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  date TEXT NOT NULL, time TEXT NOT NULL, duration INTEGER NOT NULL,
  topic TEXT NOT NULL, reminded INTEGER NOT NULL DEFAULT 0);
"""


class TestLessonStatus(ApiTestCase):

    def _status_of(self, token, lid):
        lessons = self.state(token)["db"]["lessons"]
        return next(l for l in lessons if l["id"] == lid)["status"]

    def _set(self, sc, lid, status, token=None):
        return self.ok("POST", "/api/lessons/status", {"id": lid, "status": status}, token or sc.tutor)

    def test_default_status_is_none(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        self.assertIsNone(self._status_of(sc.tutor, lid))
        self.assertIsNone(self._status_of(sc.student, lid))

    def test_set_cancelled_visible_to_both(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        d = self._set(sc, lid, "cancelled")
        self.assertTrue(d["ok"])
        self.assertEqual(d["status"], "cancelled")
        self.assertEqual(self._status_of(sc.tutor, lid), "cancelled")
        self.assertEqual(self._status_of(sc.student, lid), "cancelled")

    def test_set_rescheduled(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        self.assertEqual(self._set(sc, lid, "rescheduled")["status"], "rescheduled")
        self.assertEqual(self._status_of(sc.student, lid), "rescheduled")

    def test_clear_with_null_and_empty(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        self._set(sc, lid, "cancelled")
        self.assertIsNone(self._set(sc, lid, None)["status"])
        self.assertIsNone(self._status_of(sc.student, lid))
        self._set(sc, lid, "rescheduled")
        self.assertIsNone(self._set(sc, lid, "")["status"])
        self.assertIsNone(self._status_of(sc.tutor, lid))

    def test_overwrite_status(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        self._set(sc, lid, "cancelled")
        self._set(sc, lid, "rescheduled")
        self.assertEqual(self._status_of(sc.student, lid), "rescheduled")

    def test_student_forbidden(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        self.err("POST", "/api/lessons/status", 403, {"id": lid, "status": "cancelled"}, token=sc.student)
        self.assertIsNone(self._status_of(sc.tutor, lid))

    def test_foreign_tutor_forbidden(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        other, _ = self.register("tutor")
        self.err("POST", "/api/lessons/status", 403, {"id": lid, "status": "cancelled"}, token=other)
        self.assertIsNone(self._status_of(sc.tutor, lid))

    def test_missing_lesson_404(self):
        sc = self.scenario()
        self.err("POST", "/api/lessons/status", 404, {"id": "no-such-lesson", "status": "cancelled"}, token=sc.tutor)

    def test_invalid_status_400(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        for bad in ("foo", "done", "CANCELLED", 123, ["cancelled"]):
            self.err("POST", "/api/lessons/status", 400, {"id": lid, "status": bad}, token=sc.tutor)
        self.assertIsNone(self._status_of(sc.tutor, lid))

    def test_unauthorized_401(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        self.err("POST", "/api/lessons/status", 401, {"id": lid, "status": "cancelled"})

    def test_student_gets_notification(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc, topic="Производная")["id"]
        self._set(sc, lid, "cancelled")
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="отменено"))
        self._set(sc, lid, "rescheduled")
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="перенесено"))
        self._set(sc, lid, None)
        self.assertTrue(self.has_notif(sc.student, kind="lesson", contains="снята"))

    def test_edit_lesson_keeps_status(self):
        sc = self.scenario()
        lid = self.mk_lesson(sc)["id"]
        self._set(sc, lid, "cancelled")
        self.ok("POST", "/api/lessons/edit",
                {"id": lid, "date": _future_date(12), "time": "18:00", "topic": "Новая тема"}, sc.tutor)
        self.assertEqual(self._status_of(sc.student, lid), "cancelled")


class TestStatusMigration(unittest.TestCase):
    """Мягкая миграция: колонка status добавляется, старые занятия без отметки."""

    def _old_db(self):
        fd, path = tempfile.mkstemp(suffix=".db", prefix="kafedra_old_")
        os.close(fd)
        c = sqlite3.connect(path)
        c.executescript(OLD_LESSONS)
        c.execute("INSERT INTO lessons VALUES('old1','c1','s1','2026-12-01','10:00',60,'Старая тема',0)")
        c.commit()
        c.close()
        return path

    def _cleanup(self, path):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(path + suffix)
            except FileNotFoundError:
                pass

    def test_init_db_adds_status_keeps_old_rows(self):
        path = self._old_db()
        try:
            init_db(path)
            init_db(path)  # идемпотентно
            c = sqlite3.connect(path)
            c.row_factory = sqlite3.Row
            try:
                cols = [r[1] for r in c.execute("PRAGMA table_info(lessons)")]
                self.assertIn("status", cols)
                self.assertIn("series_id", cols)
                r = c.execute("SELECT * FROM lessons WHERE id='old1'").fetchone()
                self.assertIsNone(r["status"])
                self.assertEqual(r["topic"], "Старая тема")
                self.assertEqual(r["date"], "2026-12-01")
                self.assertEqual(r["time"], "10:00")
            finally:
                c.close()
        finally:
            self._cleanup(path)

    def test_http_server_on_migrated_db(self):
        """Сервер поднимается на старой БД; статус работает через HTTP."""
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

            tutor = ok("POST", "/api/register", {"name": "Тест Репетиторов", "email": "t@old.ru", "pass": "secret123", "role": "tutor"})["token"]
            student = ok("POST", "/api/register", {"name": "Тест Учеников", "email": "s@old.ru", "pass": "secret123", "role": "student"})["token"]
            cid, code = (lambda d: (d["courseId"], d["code"]))(ok("POST", "/api/courses", {"title": "Курс"}, tutor))
            ok("POST", "/api/join", {"code": code}, student)
            sid = ok("GET", "/api/state", token=student)["me"]["id"]
            lid = ok("POST", "/api/lessons", {"courseId": cid, "studentId": sid,
                                              "date": _future_date(10), "time": "17:00", "topic": "Тема"}, tutor)["id"]
            st, data, _ = _http(port, "POST", "/api/lessons/status", body={"id": lid, "status": "cancelled"}, token=tutor)
            self.assertEqual(st, 200, data)
            lessons = ok("GET", "/api/state", token=student)["db"]["lessons"]
            mine = next(l for l in lessons if l["id"] == lid)
            self.assertEqual(mine["status"], "cancelled")
            # старое занятие (чужой курс) не видно и не тронуто миграцией
            self.assertNotIn("old1", [l["id"] for l in lessons])
            c = sqlite3.connect(path)
            try:
                self.assertIsNone(c.execute("SELECT status FROM lessons WHERE id='old1'").fetchone()[0])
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
