#!/usr/bin/env python3
"""Выдача ДЗ нескольким конкретным ученикам (studentIds / hw_students).

Покрыты: создание с набором (видимость и уведомления только выбранным),
валидация набора, замена набора получателей в созданном ДЗ (уведомления
только новым, сброс привязки к уроку, сохранение сдач), совместимость
с одиночным назначением и черновиком «Никому».

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import types
import unittest

from test_api import ApiTestCase


class TestHwMulti(ApiTestCase):

    def _sc3(self):
        """Репетитор + курс + три подключённых ученика."""
        tutor, _ = self.register("tutor")
        cid, code = self.mk_course(tutor)
        studs = []
        for i in range(3):
            tok, _ = self.register("student", name=f"Ученик {i + 1}")
            self.join(tok, code)
            studs.append(types.SimpleNamespace(token=tok, id=self.me(tok)["id"]))
        return types.SimpleNamespace(tutor=tutor, tutor_id=self.me(tutor)["id"],
                                     student_id=studs[0].id,
                                     course=cid, code=code, studs=studs)

    def _hw(self, sc, h):
        return self.find(self.state(sc.tutor)["db"]["homeworks"], id=h)

    def _sees(self, sc, h, stud):
        return self.find(self.state(stud.token)["db"]["homeworks"], id=h) is not None

    def _hw_notifs(self, sc, stud, h):
        return [n for n in self.notifs(stud.token)
                if n["kind"] == "hw" and (n.get("link") or {}).get("hwId") == h]

    # ---------- создание с набором ----------
    def test_create_multi_visibility_and_notifs(self):
        sc = self._sc3()
        a, b, c = sc.studs
        h = self.mk_hw(sc, studentIds=[a.id, b.id])
        hw = self._hw(sc, h)
        self.assertEqual(hw["studentId"], "none")
        self.assertEqual(hw["studentIds"], sorted([a.id, b.id]))
        self.assertTrue(self._sees(sc, h, a))
        self.assertTrue(self._sees(sc, h, b))
        self.assertFalse(self._sees(sc, h, c))
        self.assertEqual(len(self._hw_notifs(sc, a, h)), 1)
        self.assertEqual(len(self._hw_notifs(sc, b, h)), 1)
        self.assertEqual(self._hw_notifs(sc, c, h), [])

    def test_create_multi_dedup(self):
        sc = self._sc3()
        a = sc.studs[0]
        h = self.mk_hw(sc, studentIds=[a.id, a.id])
        self.assertEqual(self._hw(sc, h)["studentIds"], [a.id])
        self.assertEqual(len(self._hw_notifs(sc, a, h)), 1)

    def test_create_multi_validation(self):
        sc = self._sc3()
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "X", "desc": "X",
                  "due": "2030-01-01T20:00", "studentIds": []}, sc.tutor)
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "X", "desc": "X",
                  "due": "2030-01-01T20:00", "studentIds": ["nope"]}, sc.tutor)
        outsider, _ = self.register("student")
        self.err("POST", "/api/homeworks", 400,
                 {"courseId": sc.course, "title": "X", "desc": "X",
                  "due": "2030-01-01T20:00",
                  "studentIds": [sc.studs[0].id, self.me(outsider)["id"]]}, sc.tutor)

    def test_create_multi_overrides_single(self):
        sc = self._sc3()
        a, b, _ = sc.studs
        h = self.mk_hw(sc, studentId=a.id, studentIds=[b.id])
        hw = self._hw(sc, h)
        self.assertEqual(hw["studentIds"], [b.id])
        self.assertFalse(self._sees(sc, h, a))
        self.assertTrue(self._sees(sc, h, b))

    def test_create_single_and_draft_unchanged(self):
        sc = self._sc3()
        a = sc.studs[0]
        h1 = self.mk_hw(sc, studentId=a.id)
        self.assertEqual(self._hw(sc, h1)["studentId"], a.id)
        self.assertEqual(self._hw(sc, h1)["studentIds"], [])
        h2 = self.mk_hw(sc, studentId="none")
        self.assertEqual(self._hw(sc, h2)["studentId"], "none")
        for s in sc.studs:
            self.assertFalse(self._sees(sc, h2, s))
            self.assertEqual(self._hw_notifs(sc, s, h2), [])

    # ---------- замена набора получателей ----------
    def test_replace_set_notifies_only_new(self):
        sc = self._sc3()
        a, b, c = sc.studs
        h = self.mk_hw(sc, studentIds=[a.id, b.id])
        self.ok("POST", "/api/homework-assign", {"hwId": h, "studentIds": [b.id, c.id]}, sc.tutor)
        hw = self._hw(sc, h)
        self.assertEqual(hw["studentIds"], sorted([b.id, c.id]))
        self.assertFalse(self._sees(sc, h, a))
        self.assertTrue(self._sees(sc, h, b))
        self.assertTrue(self._sees(sc, h, c))
        self.assertEqual(len(self._hw_notifs(sc, b, h)), 1)  # не дублируется
        self.assertEqual(len(self._hw_notifs(sc, c, h)), 1)  # новый получил

    def test_replace_set_keeps_submissions(self):
        sc = self._sc3()
        a, b, _ = sc.studs
        h = self.mk_hw(sc, studentIds=[a.id, b.id])
        self.submit(sc, h, "ответ", token=a.token)
        self.ok("POST", "/api/homework-assign", {"hwId": h, "studentIds": [b.id]}, sc.tutor)
        sub = self.get_sub(sc.tutor, h, a.id)
        self.assertIsNotNone(sub)  # сдачи удалённого из набора ученика живут
        self.assertEqual(sub["text"], "ответ")

    def test_replace_whole_course_no_extra_notifs(self):
        sc = self._sc3()
        h = self.mk_hw(sc)  # весь курс — все уже уведомлены при создании
        ids = [s.id for s in sc.studs]
        self.ok("POST", "/api/homework-assign", {"hwId": h, "studentIds": ids}, sc.tutor)
        for s in sc.studs:
            self.assertEqual(len(self._hw_notifs(sc, s, h)), 1)
        self.assertEqual(self._hw(sc, h)["studentIds"], sorted(ids))

    def test_replace_set_unlinks_lesson(self):
        sc = self._sc3()
        a, b, _ = sc.studs
        h = self.mk_hw(sc, studentId="none")
        lid = self.mk_lesson(sc, studentIds=[a.id, b.id])["id"]
        self.ok("POST", "/api/homework-lesson", {"hwId": h, "lessonId": lid}, sc.tutor)
        self.ok("POST", "/api/homework-assign", {"hwId": h, "studentIds": [a.id]}, sc.tutor)
        hw = self._hw(sc, h)
        self.assertIsNone(hw["lessonId"])
        self.assertEqual(hw["studentIds"], [a.id])

    def test_replace_set_validation_and_rights(self):
        sc = self._sc3()
        a = sc.studs[0]
        h = self.mk_hw(sc, studentIds=[a.id])
        self.err("POST", "/api/homework-assign", 400, {"hwId": h, "studentIds": []}, sc.tutor)
        self.err("POST", "/api/homework-assign", 400,
                 {"hwId": h, "studentIds": ["nope"]}, sc.tutor)
        self.err("POST", "/api/homework-assign", 403,
                 {"hwId": h, "studentIds": [a.id]}, a.token)
        other, _ = self.register("tutor")
        self.err("POST", "/api/homework-assign", 403,
                 {"hwId": h, "studentIds": [a.id]}, other)

    def test_single_assign_still_works(self):
        sc = self._sc3()
        a, b, _ = sc.studs
        h = self.mk_hw(sc, studentIds=[a.id, b.id])
        self.ok("POST", "/api/homework-assign", {"hwId": h, "studentId": a.id}, sc.tutor)
        hw = self._hw(sc, h)
        self.assertEqual(hw["studentId"], a.id)
        self.assertEqual(hw["studentIds"], [])
        self.assertTrue(self._sees(sc, h, a))
        self.assertFalse(self._sees(sc, h, b))


if __name__ == "__main__":
    unittest.main()