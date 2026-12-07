#!/usr/bin/env python3
"""Тесты привязки ученика к репетитору по коду и назначения курсов.

Переиспользует harness test_api.ApiTestCase (свой server.py на свободном порту,
временная БД). Покрывает: join по коду репетитора (связь + уведомления),
повторную привязку, неверный код, права (join/assign/unlink), назначение курса
привязанному ученику, отвязку с сохранением enrollments/lessons, фильтрацию
связей в /api/state, me.tutorCode, регресс кода курса и мягкую миграцию
старой схемы users (без tutor_code).

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import os
import sqlite3
import tempfile
import types
import unittest

from test_api import ApiTestCase

from kafedra.db import init_db


class TestTeacherLinks(ApiTestCase):

    def _tutor_code(self, token):
        return self.me(token)["tutorCode"]

    def _pair(self):
        """Репетитор + ученик БЕЗ курса и связи."""
        tutor, _ = self.register("tutor")
        student, _ = self.register("student")
        return types.SimpleNamespace(
            tutor=tutor, student=student,
            tutor_id=self.me(tutor)["id"], student_id=self.me(student)["id"])

    def _link(self, pr, code=None):
        return self.ok("POST", "/api/join",
                       {"code": code or self._tutor_code(pr.tutor)}, pr.student)

    def _links(self, token):
        return self.state(token)["db"]["links"]

    def _notifs(self, token, substr):
        return [n for n in self.state(token)["db"]["notifications"] if substr in n["text"]]

    # ---------- привязка по коду репетитора ----------
    def test_link_by_tutor_code(self):
        pr = self._pair()
        d = self._link(pr)
        self.assertTrue(d["ok"])
        self.assertEqual(d["tutorId"], pr.tutor_id)
        self.assertNotIn("courseId", d)
        for token in (pr.tutor, pr.student):
            links = self._links(token)
            self.assertEqual(len(links), 1)
            self.assertEqual(links[0]["tutorId"], pr.tutor_id)
            self.assertEqual(links[0]["studentId"], pr.student_id)
            self.assertIn("createdAt", links[0])
        # противоположные стороны видны в users
        self.assertIn(pr.student_id, {u["id"] for u in self.state(pr.tutor)["db"]["users"]})
        self.assertIn(pr.tutor_id, {u["id"] for u in self.state(pr.student)["db"]["users"]})
        # уведомления обеим сторонам
        nt = self._notifs(pr.tutor, "привязался к вам как ученик")
        self.assertEqual(len(nt), 1)
        self.assertEqual(nt[0]["kind"], "student")
        ns = self._notifs(pr.student, "Вы привязаны к репетитору")
        self.assertEqual(len(ns), 1)
        self.assertEqual(ns[0]["kind"], "info")

    def test_link_code_trim_and_case(self):
        pr = self._pair()
        code = self._tutor_code(pr.tutor)
        d = self._link(pr, code="  " + code.lower() + " ")
        self.assertEqual(d["tutorId"], pr.tutor_id)

    def test_relink_error(self):
        pr = self._pair()
        self._link(pr)
        d = self.err("POST", "/api/join", 400,
                     {"code": self._tutor_code(pr.tutor)}, pr.student)
        self.assertIn("уже привязаны", d["error"])
        self.assertEqual(len(self._links(pr.student)), 1)

    def test_bad_code(self):
        pr = self._pair()
        d = self.err("POST", "/api/join", 400, {"code": "ZZZZZZ"}, pr.student)
        self.assertEqual(d["error"], "Код не найден")

    def test_join_by_tutor_forbidden(self):
        pr = self._pair()
        self.err("POST", "/api/join", 403, {"code": self._tutor_code(pr.tutor)}, pr.tutor)

    # ---------- назначение курса ----------
    def test_assign_creates_enrollment(self):
        pr = self._pair()
        self._link(pr)
        cid, _ = self.mk_course(pr.tutor, title="Физика")
        d = self.ok("POST", "/api/assign-student",
                    {"courseId": cid, "studentId": pr.student_id}, pr.tutor)
        self.assertEqual(d, {"ok": True, "courseId": cid})
        st = self.state(pr.student)
        self.assertIn(cid, {c["id"] for c in st["db"]["courses"]})
        self.assertTrue(any(e["courseId"] == cid and e["studentId"] == pr.student_id
                            for e in st["db"]["enrollments"]))
        ns = self._notifs(pr.student, "назначил вам курс «Физика»")
        self.assertEqual(len(ns), 1)
        self.assertEqual(ns[0]["kind"], "info")
        self.assertEqual(ns[0]["link"], {"courseId": cid, "tab": "schedule"})

    def test_assign_without_link(self):
        pr = self._pair()
        cid, _ = self.mk_course(pr.tutor)
        d = self.err("POST", "/api/assign-student", 400,
                     {"courseId": cid, "studentId": pr.student_id}, pr.tutor)
        self.assertIn("не привязан", d["error"])

    def test_assign_already_enrolled(self):
        pr = self._pair()
        self._link(pr)
        cid, code = self.mk_course(pr.tutor)
        self.join(pr.student, code)
        d = self.err("POST", "/api/assign-student", 400,
                     {"courseId": cid, "studentId": pr.student_id}, pr.tutor)
        self.assertIn("уже подключён", d["error"])

    def test_assign_foreign_course(self):
        pr = self._pair()
        self._link(pr)
        other, _ = self.register("tutor")
        cid, _ = self.mk_course(other)
        self.err("POST", "/api/assign-student", 403,
                 {"courseId": cid, "studentId": pr.student_id}, pr.tutor)

    def test_assign_by_student(self):
        pr = self._pair()
        self._link(pr)
        cid, _ = self.mk_course(pr.tutor)
        self.err("POST", "/api/assign-student", 403,
                 {"courseId": cid, "studentId": pr.student_id}, pr.student)

    # ---------- отвязка ----------
    def test_unlink_keeps_enrollments_and_lessons(self):
        pr = self._pair()
        self._link(pr)
        cid, _ = self.mk_course(pr.tutor)
        self.ok("POST", "/api/assign-student",
                {"courseId": cid, "studentId": pr.student_id}, pr.tutor)
        pr.course = cid
        lid = self.mk_lesson(pr, topic="Тема")["id"]
        self.ok("POST", "/api/unlink-student", {"studentId": pr.student_id}, pr.tutor)
        self.assertEqual(self._links(pr.tutor), [])
        self.assertEqual(self._links(pr.student), [])
        st = self.state(pr.student)
        self.assertTrue(any(e["courseId"] == cid and e["studentId"] == pr.student_id
                            for e in st["db"]["enrollments"]))
        self.assertIn(lid, {l["id"] for l in st["db"]["lessons"]})
        ns = self._notifs(pr.student, "отвязал вас от себя")
        self.assertEqual(len(ns), 1)
        self.assertIn("Курсы и занятия сохранены", ns[0]["text"])

    def test_unlink_without_link(self):
        pr = self._pair()
        self.err("POST", "/api/unlink-student", 404,
                 {"studentId": pr.student_id}, pr.tutor)

    def test_unlink_by_student(self):
        pr = self._pair()
        self._link(pr)
        self.err("POST", "/api/unlink-student", 403,
                 {"studentId": pr.student_id}, pr.student)

    # ---------- фильтрация и me ----------
    def test_foreign_links_not_visible(self):
        pr = self._pair()
        other = self._pair()
        self._link(other)
        self.assertEqual(self._links(pr.tutor), [])
        self.assertEqual(self._links(pr.student), [])
        self.assertNotIn(other.student_id, {u["id"] for u in self.state(pr.tutor)["db"]["users"]})
        self.assertNotIn(other.tutor_id, {u["id"] for u in self.state(pr.student)["db"]["users"]})

    def test_me_tutor_code(self):
        pr = self._pair()
        code = self._tutor_code(pr.tutor)
        self.assertIsInstance(code, str)
        self.assertEqual(len(code), 6)
        self.assertNotIn("tutorCode", self.me(pr.student))

    # ---------- регресс: код курса ----------
    def test_course_code_still_joins(self):
        sc = self.scenario()  # join по коду курса внутри
        st = self.state(sc.student)
        self.assertIn(sc.course, {c["id"] for c in st["db"]["courses"]})
        self.assertTrue(any(e["courseId"] == sc.course and e["studentId"] == sc.student_id
                            for e in st["db"]["enrollments"]))
        self.assertEqual(self._links(sc.student), [])


# схема users ДО появления tutor_code
OLD_USERS = """
CREATE TABLE users(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  pass TEXT NOT NULL, role TEXT NOT NULL, created_at INTEGER NOT NULL);
"""


class TestTutorCodeMigration(unittest.TestCase):
    """Мягкая миграция: tutor_code добавляется, старым репетиторам генерируется."""

    def _old_db(self):
        fd, path = tempfile.mkstemp(suffix=".db", prefix="kafedra_old_links_")
        os.close(fd)
        c = sqlite3.connect(path)
        c.executescript(OLD_USERS)
        for i in range(3):
            c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                      (f"t{i}", f"Репетитор {i}", f"t{i}@old.ru", "x", "tutor", 1701111100000))
        c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                  ("s1", "Ученик", "s1@old.ru", "x", "student", 1701111100000))
        c.commit()
        c.close()
        return path

    def _cleanup(self, path):
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.unlink(path + suffix)
            except FileNotFoundError:
                pass

    def test_init_db_adds_tutor_code_and_backfills(self):
        path = self._old_db()
        try:
            init_db(path)
            c = sqlite3.connect(path)
            c.row_factory = sqlite3.Row
            try:
                cols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
                self.assertIn("tutor_code", cols)
                idx = [r[1] for r in c.execute("PRAGMA index_list(users)")]
                self.assertIn("idx_users_tutor_code", idx)
                rows = c.execute("SELECT * FROM users ORDER BY id").fetchall()
                codes = [r["tutor_code"] for r in rows if r["role"] == "tutor"]
                self.assertEqual(len(codes), 3)
                self.assertTrue(all(code and len(code) == 6 for code in codes))
                self.assertEqual(len(set(codes)), 3)  # уникальны
                student = next(r for r in rows if r["id"] == "s1")
                self.assertIsNone(student["tutor_code"])
                self.assertEqual(student["name"], "Ученик")  # старые строки не тронуты
            finally:
                c.close()
            init_db(path)  # идемпотентно: коды не перегенерируются
            c = sqlite3.connect(path)
            try:
                again = [r[0] for r in c.execute(
                    "SELECT tutor_code FROM users WHERE role='tutor' ORDER BY id")]
                self.assertEqual(again, codes)
            finally:
                c.close()
        finally:
            self._cleanup(path)


if __name__ == "__main__":
    unittest.main()
