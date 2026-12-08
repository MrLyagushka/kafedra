#!/usr/bin/env python3
"""Полное удаление ДЗ: POST /api/homework-delete (каскад, уведомления, права).

Переиспользует harness test_hw_targeting.HwTargetingCase (свой server.py,
временная БД). Каскад проверяется напрямую в sqlite (self.db_path).

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import base64
import json
import sqlite3

from test_hw_targeting import HwTargetingCase, _past_date


def _b64(s):
    return base64.b64encode(s.encode()).decode()


class TestHwDelete(HwTargetingCase):

    def _delete(self, sc, hid, token=None):
        return self.ok("POST", "/api/homework-delete", {"hwId": hid}, token or sc.tutor)

    def _deleted_notifs(self, token, title):
        return [n for n in self.notifs(token)
                if n["kind"] == "hw" and "удалено репетитором" in n["text"] and title in n["text"]]

    def test_delete_draft_none_no_notifs(self):
        sc = self._sc()
        hid = self._hw(sc, title="Черновик на удаление", studentId="none")
        self._delete(sc, hid)
        self.assertIsNone(self._view(sc.tutor, hid))
        for tok in sc.students:
            self.assertEqual(self._hw_notifs(tok, "Черновик на удаление"), [])

    def test_delete_cascades_and_notifies(self):
        sc = self._sc(1)
        hid = self._hw(sc, title="Каскад", kind="test", studentId=sc.student_id,
                       questions=[{"text": "2+2 = ?", "qtype": "input", "correct": "4"}],
                       files=[{"name": "hw.txt", "data": _b64("материал")}])
        hw = self._view(sc.tutor, hid)
        qid = hw["questions"][0]["id"]
        self.submit(sc, hid, json.dumps({qid: "4"}),
                    addFiles=[{"name": "ans.txt", "data": _b64("ответ")}])
        self.submit(sc, hid, json.dumps({qid: "5"}))  # вторая попытка → версия
        sub = self.get_sub(sc.tutor, hid, sc.student_id)
        self.grade(sc, sub["id"], 4)
        self.assertTrue(self.has_notif(sc.tutor, kind="submission", contains="Каскад"))
        self._delete(sc, hid)
        self.assertIsNone(self._view(sc.tutor, hid))
        self.assertIsNone(self.get_sub(sc.tutor, hid, sc.student_id))
        self.assertEqual(len(self._deleted_notifs(sc.student, "Каскад")), 1)
        c = sqlite3.connect(self.db_path)
        for sql, args in [
            ("SELECT COUNT(*) FROM homeworks WHERE id=?", (hid,)),
            ("SELECT COUNT(*) FROM questions WHERE hw_id=?", (hid,)),
            ("SELECT COUNT(*) FROM submissions WHERE hw_id=?", (hid,)),
            ("SELECT COUNT(*) FROM submission_versions WHERE sub_id=?", (sub["id"],)),
            ("SELECT COUNT(*) FROM hw_students WHERE hw_id=?", (hid,)),
            ("SELECT COUNT(*) FROM files WHERE owner_type='hw' AND owner_id=?", (hid,)),
            ("SELECT COUNT(*) FROM files WHERE owner_type='question' AND owner_id=?", (qid,)),
            ("SELECT COUNT(*) FROM files WHERE owner_type='submission' AND owner_id=?", (sub["id"],)),
            ("SELECT COUNT(*) FROM notifications WHERE link LIKE ?", ('%"hwId": "' + hid + '"%',)),
        ]:
            self.assertEqual(c.execute(sql, args).fetchone()[0], 0, sql)
        c.close()

    def test_delete_whole_course_notifies_all(self):
        sc = self._sc(2)
        hid = self._hw(sc, title="Общее")
        self._delete(sc, hid)
        for tok in sc.students:
            self.assertEqual(len(self._deleted_notifs(tok, "Общее")), 1)

    def test_delete_individual_notifies_only_target(self):
        sc = self._sc(2)
        hid = self._hw(sc, title="Личное", studentId=sc.sids[0])
        self._delete(sc, hid)
        self.assertEqual(len(self._deleted_notifs(sc.students[0], "Личное")), 1)
        self.assertEqual(self._deleted_notifs(sc.students[1], "Личное"), [])

    def test_delete_permissions(self):
        sc = self._sc(1)
        hid = self._hw(sc, studentId="none")
        other, _ = self.register("tutor")
        self.err("POST", "/api/homework-delete", 403, {"hwId": hid}, other)
        self.err("POST", "/api/homework-delete", 403, {"hwId": hid}, sc.student)
        self.err("POST", "/api/homework-delete", 404, {"hwId": "nope"}, sc.tutor)
        self.err("POST", "/api/homework-delete", 401, {"hwId": hid})
        self.assertIsNotNone(self._view(sc.tutor, hid))

    def test_delete_archived_course_404(self):
        sc = self._sc(1)
        hid = self._hw(sc, studentId="none")
        self.ok("POST", "/api/courses/delete", {"id": sc.course}, sc.tutor)
        self.err("POST", "/api/homework-delete", 404, {"hwId": hid}, sc.tutor)

    def test_delete_lesson_hw_keeps_lesson(self):
        sc = self._sc(1)
        lid = self._lesson(sc, date=_past_date(1))
        hid = self._hw(sc, title="К уроку на удаление", studentId="none")
        self._link(sc, hid, lid)
        self.state(sc.student)  # run_lesson_hw: авто-выдача участнику
        self.assertEqual(len(self._view(sc.student, hid)["studentIds"]), 1)
        self._delete(sc, hid)
        self.assertIsNone(self._view(sc.tutor, hid))
        self.assertEqual(len(self._deleted_notifs(sc.student, "К уроку на удаление")), 1)
        c = sqlite3.connect(self.db_path)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM lessons WHERE id=?", (lid,)).fetchone()[0], 1)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM lesson_students WHERE lesson_id=?", (lid,)).fetchone()[0], 1)
        c.close()