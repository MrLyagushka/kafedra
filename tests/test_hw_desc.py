#!/usr/bin/env python3
"""Описание ДЗ: создание теста с описанием и POST /api/homework-desc (правка/очистка).

Переиспользует harness test_api.ApiTestCase. Описание доступно обоим форматам
(text — обязательное, test — необязательное); правка только репетитором-владельцем
курса, <=2000 символов, пустая строка очищает; архивный курс закрыт (404).

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
from test_api import ApiTestCase


class TestHwDesc(ApiTestCase):

    def _hw(self, sc, **extra):
        return self.mk_hw(sc, **extra)

    def _desc(self, token, hid):
        return self.find(self.state(token)["db"]["homeworks"], id=hid)["desc"]

    def test_create_test_with_desc(self):
        sc = self.scenario()
        hid = self._hw(sc, kind="test", desc="Пояснение к тесту",
                       questions=[{"text": "2+2?", "qtype": "input", "correct": "4"}])
        self.assertEqual(self._desc(sc.tutor, hid), "Пояснение к тесту")
        self.assertEqual(self._desc(sc.student, hid), "Пояснение к тесту")

    def test_update_desc(self):
        sc = self.scenario()
        hid = self._hw(sc)
        self.ok("POST", "/api/homework-desc", {"hwId": hid, "desc": "Новое описание"}, sc.tutor)
        self.assertEqual(self._desc(sc.tutor, hid), "Новое описание")
        self.assertEqual(self._desc(sc.student, hid), "Новое описание")

    def test_clear_desc(self):
        sc = self.scenario()
        hid = self._hw(sc)
        self.ok("POST", "/api/homework-desc", {"hwId": hid, "desc": "   "}, sc.tutor)
        self.assertEqual(self._desc(sc.tutor, hid), "")

    def test_too_long(self):
        sc = self.scenario()
        hid = self._hw(sc)
        self.err("POST", "/api/homework-desc", 400, {"hwId": hid, "desc": "x" * 2001}, sc.tutor)
        self.assertEqual(self._desc(sc.tutor, hid), "Задание")

    def test_foreign_tutor(self):
        sc = self.scenario()
        hid = self._hw(sc)
        other, _ = self.register("tutor", name="Чужой")
        self.err("POST", "/api/homework-desc", 403, {"hwId": hid, "desc": "Взлом"}, other)

    def test_student_forbidden(self):
        sc = self.scenario()
        hid = self._hw(sc)
        self.err("POST", "/api/homework-desc", 403, {"hwId": hid, "desc": "Взлом"}, sc.student)

    def test_missing_hw(self):
        sc = self.scenario()
        self.err("POST", "/api/homework-desc", 404, {"hwId": "nope", "desc": "Текст"}, sc.tutor)

    def test_archived_course_closed(self):
        sc = self.scenario()
        hid = self._hw(sc)
        self.ok("POST", "/api/courses/delete", {"id": sc.course}, sc.tutor)
        self.err("POST", "/api/homework-desc", 404, {"hwId": hid, "desc": "Текст"}, sc.tutor)
