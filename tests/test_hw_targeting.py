#!/usr/bin/env python3
"""Нацеливание ДЗ: «Никому» (none), переназначение, привязка к уроку + авто-выдача.

Переиспользует harness test_api.ApiTestCase (свой server.py, временная БД).
Покрывает: создание studentId="none" (без уведомлений, скрыто от учеников),
POST /api/homework-assign (видимость переходит, hw_students/lesson сброшены),
POST /api/homework-lesson и run_lesson_hw на /api/state (несколько учеников
урока получают ДЗ и уведомления однократно; будущий/отменённый урок не выдаёт;
отвязка; права доступа; сдача выданного ДЗ участником).

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import datetime
import types

from test_api import ApiTestCase, _future_date


def _past_date(days=1):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


class HwTargetingCase(ApiTestCase):

    def _sc(self, n_students=2):
        """Репетитор + n учеников: связь по коду репетитора + курс с подключением."""
        tutor, _ = self.register("tutor")
        tcode = self.me(tutor)["tutorCode"]
        cid, ccode = self.mk_course(tutor)
        students, sids = [], []
        for i in range(n_students):
            tok, _ = self.register("student", name=f"Ученик {i}")
            self.ok("POST", "/api/join", {"code": tcode}, tok)
            self.join(tok, ccode)
            students.append(tok)
            sids.append(self.me(tok)["id"])
        return types.SimpleNamespace(tutor=tutor, course=cid, code=ccode,
                                     students=students, sids=sids,
                                     student=students[0], student_id=sids[0])

    def _hw(self, sc, title="ДЗ к уроку", **extra):
        return self.mk_hw(sc, title=title, **extra)

    def _view(self, token, hid):
        return self.find(self.state(token)["db"]["homeworks"], id=hid)

    def _lesson(self, sc, sids=None, date=None, time_="10:00"):
        return self.ok("POST", "/api/lessons",
                       {"courseId": sc.course, "studentIds": sids if sids is not None else sc.sids,
                        "date": date or _past_date(1), "time": time_, "topic": "Тема урока"},
                       sc.tutor)["id"]

    def _link(self, sc, hid, lid):
        return self.ok("POST", "/api/homework-lesson", {"hwId": hid, "lessonId": lid}, sc.tutor)

    def _hw_notifs(self, token, title):
        return [n for n in self.notifs(token) if n["kind"] == "hw" and title in n["text"]]


class TestHwNone(HwTargetingCase):

    def test_create_none_hidden_no_notifs(self):
        sc = self._sc()
        hid = self._hw(sc, studentId="none")
        ht = self._view(sc.tutor, hid)
        self.assertEqual(ht["studentId"], "none")
        self.assertEqual(ht["studentIds"], [])
        self.assertIsNone(ht["lessonId"])
        for tok in sc.students:
            self.assertIsNone(self._view(tok, hid))
            self.assertEqual(self._hw_notifs(tok, "ДЗ к уроку"), [])

    def test_unenrolled_still_rejected(self):
        sc = self._sc()
        stranger, _ = self.register("student")
        data = self.err("POST", "/api/homeworks", 400,
                        {"courseId": sc.course, "title": "ДЗ", "desc": "Задание",
                         "due": _future_date(7) + "T20:00", "studentId": self.me(stranger)["id"]},
                        sc.tutor)
        self.assertIn("не подключён", data["error"])

    def test_none_draft_submit_forbidden(self):
        sc = self._sc()
        hid = self._hw(sc, studentId="none")
        self.err("POST", "/api/submissions", 403, {"hwId": hid, "text": "Ответ"}, sc.student)


class TestHwReassign(HwTargetingCase):

    def test_reassign_moves_visibility_and_notifies(self):
        sc = self._sc()
        hid = self._hw(sc, studentId="none")
        self.assertEqual(self.ok("POST", "/api/homework-assign",
                                 {"hwId": hid, "studentId": sc.sids[1]}, sc.tutor), {"ok": True})
        ht = self._view(sc.tutor, hid)
        self.assertEqual(ht["studentId"], sc.sids[1])
        self.assertEqual(ht["studentIds"], [])
        self.assertIsNone(ht["lessonId"])
        self.assertIsNotNone(self._view(sc.students[1], hid))
        self.assertIsNone(self._view(sc.students[0], hid))
        self.assertEqual(len(self._hw_notifs(sc.students[1], "ДЗ к уроку")), 1)
        self.assertEqual(self._hw_notifs(sc.students[0], "ДЗ к уроку"), [])

    def test_reassign_clears_hw_students_and_lesson(self):
        sc = self._sc()
        lid = self._lesson(sc)
        hid = self._hw(sc, studentId="none")
        self._link(sc, hid, lid)
        self.state(sc.tutor)  # триггер авто-выдачи
        self.assertEqual(sorted(self._view(sc.tutor, hid)["studentIds"]), sorted(sc.sids))
        self.ok("POST", "/api/homework-assign", {"hwId": hid, "studentId": sc.sids[0]}, sc.tutor)
        ht = self._view(sc.tutor, hid)
        self.assertEqual(ht["studentId"], sc.sids[0])
        self.assertEqual(ht["studentIds"], [])
        self.assertIsNone(ht["lessonId"])
        self.assertIsNotNone(self._view(sc.students[0], hid))
        self.assertIsNone(self._view(sc.students[1], hid))  # потерял доступ через hw_students

    def test_reassign_requires_enrolled(self):
        sc = self._sc()
        hid = self._hw(sc, studentId="none")
        stranger, _ = self.register("student")
        for sid in (self.me(stranger)["id"], "none", "", None):
            self.err("POST", "/api/homework-assign", 400, {"hwId": hid, "studentId": sid}, sc.tutor)
        self.assertEqual(self._view(sc.tutor, hid)["studentId"], "none")

    def test_reassign_permissions(self):
        sc = self._sc()
        hid = self._hw(sc, studentId="none")
        other, _ = self.register("tutor")
        self.err("POST", "/api/homework-assign", 403, {"hwId": hid, "studentId": sc.sids[0]}, other)
        self.err("POST", "/api/homework-assign", 403, {"hwId": hid, "studentId": sc.sids[0]}, sc.student)
        self.err("POST", "/api/homework-assign", 404, {"hwId": "nope", "studentId": sc.sids[0]}, sc.tutor)
        self.err("POST", "/api/homework-assign", 401, {"hwId": hid, "studentId": sc.sids[0]})

    def test_reassign_archived_course_closed(self):
        sc = self._sc()
        hid = self._hw(sc, studentId="none")
        self.ok("POST", "/api/courses/delete", {"id": sc.course}, sc.tutor)
        self.err("POST", "/api/homework-assign", 404, {"hwId": hid, "studentId": sc.sids[0]}, sc.tutor)


class TestHwLesson(HwTargetingCase):

    def test_link_and_auto_issue_to_all_participants(self):
        sc = self._sc()
        lid = self._lesson(sc)
        hid = self._hw(sc, studentId="none")
        self.assertEqual(self._link(sc, hid, lid), {"ok": True})
        self.state(sc.tutor)  # урок в прошлом → авто-выдача
        ht = self._view(sc.tutor, hid)
        self.assertEqual(ht["lessonId"], lid)
        self.assertEqual(ht["studentId"], "none")
        self.assertEqual(sorted(ht["studentIds"]), sorted(sc.sids))
        for tok in sc.students:
            hv = self._view(tok, hid)
            self.assertIsNotNone(hv)
            self.assertEqual(sorted(hv["studentIds"]), sorted(sc.sids))
            self.assertEqual(len(self._hw_notifs(tok, "ДЗ к уроку")), 1)

    def test_issue_idempotent(self):
        sc = self._sc()
        lid = self._lesson(sc)
        hid = self._hw(sc, studentId="none")
        self._link(sc, hid, lid)
        for tok in [sc.tutor] + sc.students + [sc.tutor]:
            self.state(tok)
        for tok in sc.students:
            self.assertEqual(len(self._hw_notifs(tok, "ДЗ к уроку")), 1)
        self.assertEqual(sorted(self._view(sc.tutor, hid)["studentIds"]), sorted(sc.sids))

    def test_future_lesson_not_issued(self):
        sc = self._sc()
        lid = self._lesson(sc, date=_future_date(5), time_="17:00")
        hid = self._hw(sc, studentId="none")
        self._link(sc, hid, lid)
        self.state(sc.tutor)
        ht = self._view(sc.tutor, hid)
        self.assertEqual(ht["lessonId"], lid)
        self.assertEqual(ht["studentIds"], [])
        for tok in sc.students:
            self.assertIsNone(self._view(tok, hid))
            self.assertEqual(self._hw_notifs(tok, "ДЗ к уроку"), [])

    def test_cancelled_lesson_not_issued_then_retry(self):
        sc = self._sc()
        lid = self._lesson(sc)
        self.ok("POST", "/api/lessons/status", {"id": lid, "status": "cancelled"}, sc.tutor)
        hid = self._hw(sc, studentId="none")
        self._link(sc, hid, lid)
        self.state(sc.tutor)
        self.assertEqual(self._view(sc.tutor, hid)["studentIds"], [])
        for tok in sc.students:
            self.assertIsNone(self._view(tok, hid))
            self.assertEqual(self._hw_notifs(tok, "ДЗ к уроку"), [])
        # снятие отмены → выдача при следующем /api/state (флаг ещё 0)
        self.ok("POST", "/api/lessons/status", {"id": lid, "status": None}, sc.tutor)
        self.state(sc.tutor)
        self.assertEqual(sorted(self._view(sc.tutor, hid)["studentIds"]), sorted(sc.sids))
        for tok in sc.students:
            self.assertEqual(len(self._hw_notifs(tok, "ДЗ к уроку")), 1)

    def test_unlink_stops_issue(self):
        sc = self._sc()
        lid = self._lesson(sc)
        hid = self._hw(sc, studentId="none")
        self._link(sc, hid, lid)
        for raw in (None, ""):
            self.assertEqual(self.ok("POST", "/api/homework-lesson",
                                     {"hwId": hid, "lessonId": raw}, sc.tutor), {"ok": True})
            self.assertIsNone(self._view(sc.tutor, hid)["lessonId"])
        self.state(sc.tutor)
        self.assertEqual(self._view(sc.tutor, hid)["studentIds"], [])
        for tok in sc.students:
            self.assertEqual(self._hw_notifs(tok, "ДЗ к уроку"), [])

    def test_issue_narrows_course_wide_hw(self):
        sc = self._sc()
        outsider, _ = self.register("student")  # enrolled, но не участник урока
        self.join(outsider, sc.code)
        lid = self._lesson(sc, sids=[sc.sids[0]])
        hid = self._hw(sc)  # studentId=None — на весь курс
        self.assertIsNotNone(self._view(outsider, hid))
        self._link(sc, hid, lid)
        self.state(sc.tutor)
        self.assertEqual(self._view(sc.tutor, hid)["studentIds"], [sc.sids[0]])
        self.assertIsNotNone(self._view(sc.students[0], hid))
        self.assertIsNone(self._view(outsider, hid))
        self.assertIsNone(self._view(sc.students[1], hid))

    def test_link_validates_lesson_course(self):
        sc = self._sc()
        hid = self._hw(sc, studentId="none")
        other_cid, other_code = self.mk_course(sc.tutor, title="Другой курс")
        self.join(sc.students[0], other_code)
        other_lid = self.ok("POST", "/api/lessons",
                            {"courseId": other_cid, "studentId": sc.sids[0],
                             "date": _past_date(1), "time": "10:00", "topic": "Чужое"},
                            sc.tutor)["id"]
        self.err("POST", "/api/homework-lesson", 400, {"hwId": hid, "lessonId": other_lid}, sc.tutor)
        self.err("POST", "/api/homework-lesson", 400, {"hwId": hid, "lessonId": "nope"}, sc.tutor)
        self.assertIsNone(self._view(sc.tutor, hid)["lessonId"])

    def test_link_permissions(self):
        sc = self._sc()
        lid = self._lesson(sc)
        hid = self._hw(sc, studentId="none")
        other, _ = self.register("tutor")
        self.err("POST", "/api/homework-lesson", 403, {"hwId": hid, "lessonId": lid}, other)
        self.err("POST", "/api/homework-lesson", 403, {"hwId": hid, "lessonId": lid}, sc.student)
        self.err("POST", "/api/homework-lesson", 404, {"hwId": "nope", "lessonId": lid}, sc.tutor)
        self.err("POST", "/api/homework-lesson", 401, {"hwId": hid, "lessonId": lid})
        self.ok("POST", "/api/courses/delete", {"id": sc.course}, sc.tutor)
        self.err("POST", "/api/homework-lesson", 404, {"hwId": hid, "lessonId": lid}, sc.tutor)

    def test_deleted_lesson_skipped(self):
        sc = self._sc()
        lid = self._lesson(sc)
        hid = self._hw(sc, studentId="none")
        self._link(sc, hid, lid)
        self.ok("DELETE", f"/api/lessons/{lid}", token=sc.tutor)
        self.state(sc.tutor)  # не падает, не выдаёт
        ht = self._view(sc.tutor, hid)
        self.assertEqual(ht["lessonId"], lid)
        self.assertEqual(ht["studentIds"], [])
        for tok in sc.students:
            self.assertEqual(self._hw_notifs(tok, "ДЗ к уроку"), [])

    def test_issued_student_can_submit_outsider_cannot(self):
        sc = self._sc()
        lid = self._lesson(sc, sids=[sc.sids[0]])
        hid = self._hw(sc, studentId="none")
        self._link(sc, hid, lid)
        self.state(sc.tutor)
        self.submit(sc, hid, "Ответ участника", token=sc.students[0])
        self.assertIsNotNone(self.get_sub(sc.tutor, hid, sc.sids[0]))
        self.err("POST", "/api/submissions", 403, {"hwId": hid, "text": "Ответ"}, sc.students[1])


if __name__ == "__main__":
    import unittest
    unittest.main()