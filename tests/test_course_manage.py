#!/usr/bin/env python3
"""Управление курсом: редактирование (POST /api/courses/edit) и архив (POST /api/courses/delete).

Переиспользует harness test_api.ApiTestCase (свой server.py на свободном порту,
временная БД). Удаление = archived=1 БЕЗ каскада: курс скрыт из state репетитора
и ученика, /api/join по коду даёт ошибку, course_or_404 → 404 (уроки/ДЗ/файлы
курса закрыты); данные в БД целы, счётчик оплаченных НЕ меняется (lessons_done
считает занятия архивных курсов). Edit — только tutor-владелец, валидация как
при create.

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import datetime
import sqlite3
import types

from test_api import ApiTestCase, _future_date


def _past_date(days=1):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


class TestCourseManage(ApiTestCase):

    def _sc(self):
        """Репетитор + ученик: связь по коду репетитора + курс с подключением."""
        tutor, _ = self.register("tutor")
        student, _ = self.register("student")
        tutor_id, student_id = self.me(tutor)["id"], self.me(student)["id"]
        self.ok("POST", "/api/join", {"code": self.me(tutor)["tutorCode"]}, student)
        cid, code = self.mk_course(tutor, title="Математика", subject="Математика", desc="Описание")
        self.join(student, code)
        return types.SimpleNamespace(tutor=tutor, student=student, tutor_id=tutor_id,
                                     student_id=student_id, course=cid, code=code)

    def _link(self, token, sc):
        return self.find(self.state(token)["db"]["links"],
                         tutorId=sc.tutor_id, studentId=sc.student_id)

    # ---------- редактирование ----------
    def test_edit_fields(self):
        sc = self._sc()
        self.ok("POST", "/api/courses/edit",
                {"id": sc.course, "title": "Физика", "subject": "Физика",
                 "descr": "Новое описание"}, sc.tutor)
        for tok in (sc.tutor, sc.student):
            course = self.find(self.state(tok)["db"]["courses"], id=sc.course)
            self.assertEqual(course["title"], "Физика")
            self.assertEqual(course["subject"], "Физика")
            self.assertEqual(course["desc"], "Новое описание")

    def test_edit_empty_title(self):
        sc = self._sc()
        self.err("POST", "/api/courses/edit", 400, {"id": sc.course, "title": "   "}, sc.tutor)
        self.assertEqual(self.find(self.state(sc.tutor)["db"]["courses"], id=sc.course)["title"],
                         "Математика")

    def test_edit_foreign_tutor_403(self):
        sc = self._sc()
        other, _ = self.register("tutor")
        self.err("POST", "/api/courses/edit", 403, {"id": sc.course, "title": "Чужой"}, other)
        self.assertEqual(self.find(self.state(sc.tutor)["db"]["courses"], id=sc.course)["title"],
                         "Математика")

    def test_edit_student_403(self):
        sc = self._sc()
        self.err("POST", "/api/courses/edit", 403, {"id": sc.course, "title": "Чужой"}, sc.student)

    def test_edit_unknown_404(self):
        tutor, _ = self.register("tutor")
        self.err("POST", "/api/courses/edit", 404, {"id": "nope", "title": "Курс"}, tutor)

    def test_edit_requires_auth(self):
        self.err("POST", "/api/courses/edit", 401, {"id": "x", "title": "Курс"})

    # ---------- архив: скрыт везде ----------
    def test_delete_archives_and_hides(self):
        sc = self._sc()
        lid = self.mk_lesson(sc, date=_future_date(3))["id"]
        hw = self.mk_hw(sc)
        self.submit(sc, hw, "Ответ")
        self.ok("POST", "/api/courses/delete", {"id": sc.course}, sc.tutor)
        for tok in (sc.tutor, sc.student):
            db = self.state(tok)["db"]
            self.assertIsNone(self.find(db["courses"], id=sc.course))
            self.assertIsNone(self.find(db["lessons"], id=lid))
            self.assertIsNone(self.find(db["homeworks"], id=hw))
            self.assertIsNone(self.find(db["enrollments"], courseId=sc.course))
        # join по коду архивного курса — ошибка
        data = self.err("POST", "/api/join", 400, {"code": sc.code}, sc.student)
        self.assertIn("не найден", data["error"])
        # course_or_404 считает архив отсутствующим → уроки/ДЗ/edit закрыты
        self.err("POST", "/api/lessons", 404,
                 {"courseId": sc.course, "studentId": sc.student_id,
                  "date": _future_date(), "time": "17:00", "topic": "Тема"}, sc.tutor)
        self.err("POST", "/api/homeworks", 404,
                 {"courseId": sc.course, "title": "ДЗ", "desc": "Задание",
                  "due": _future_date(7) + "T20:00"}, sc.tutor)
        self.err("POST", "/api/courses/edit", 404, {"id": sc.course, "title": "Курс"}, sc.tutor)
        self.err("POST", "/api/courses/delete", 404, {"id": sc.course}, sc.tutor)

    def test_delete_keeps_data_and_paid(self):
        sc = self._sc()
        self.ok("POST", "/api/students/paid", {"studentId": sc.student_id, "paid": 5}, sc.tutor)
        self.mk_lesson(sc, date=_past_date(2), time_="10:00")
        self.assertEqual(self._link(sc.student, sc)["remaining"], 4)
        hw = self.mk_hw(sc)
        self.submit(sc, hw, "Ответ")
        self.ok("POST", "/api/courses/delete", {"id": sc.course}, sc.tutor)
        # счётчик оплаченных не изменился: занятия архивных курсов считаются
        self.assertEqual(self._link(sc.student, sc)["remaining"], 4)
        self.assertEqual(self._link(sc.tutor, sc)["paid"], 5)
        # данные в БД целы (архив, не каскадное удаление)
        c = sqlite3.connect(self.db_path)
        try:
            self.assertEqual(c.execute("SELECT archived FROM courses WHERE id=?",
                                       (sc.course,)).fetchone()[0], 1)
            for table in ("lessons", "homeworks", "enrollments"):
                self.assertEqual(c.execute(f"SELECT COUNT(*) FROM {table} WHERE course_id=?",
                                           (sc.course,)).fetchone()[0], 1, table)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM submissions WHERE student_id=?",
                                       (sc.student_id,)).fetchone()[0], 1)
        finally:
            c.close()

    def test_delete_foreign_tutor_403(self):
        sc = self._sc()
        other, _ = self.register("tutor")
        self.err("POST", "/api/courses/delete", 403, {"id": sc.course}, other)
        self.assertIsNotNone(self.find(self.state(sc.tutor)["db"]["courses"], id=sc.course))

    def test_delete_student_403(self):
        sc = self._sc()
        self.err("POST", "/api/courses/delete", 403, {"id": sc.course}, sc.student)

    def test_delete_requires_auth(self):
        self.err("POST", "/api/courses/delete", 401, {"id": "x"})


if __name__ == "__main__":
    import unittest
    unittest.main()
