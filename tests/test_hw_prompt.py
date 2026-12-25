#!/usr/bin/env python3
"""Свой промт ДЗ репетитора: /api/hw-prompt + me.hwPrompt в /api/state.

Покрыты: стандарт (NULL), сохранение/сброс, лимит длины, права (только
репетитор), персистентность между сессиями, отсутствие поля у ученика.

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import unittest

from test_api import ApiTestCase


class TestHwPrompt(ApiTestCase):

    def test_default_is_none(self):
        tutor, _ = self.register("tutor")
        self.assertIsNone(self.me(tutor)["hwPrompt"])
        student, _ = self.register("student")
        self.assertNotIn("hwPrompt", self.me(student))

    def test_set_and_reset(self):
        tutor, _ = self.register("tutor")
        d = self.ok("POST", "/api/hw-prompt", {"prompt": "Мой промт: {title}"}, tutor)
        self.assertEqual(d["hwPrompt"], "Мой промт: {title}")
        self.assertEqual(self.me(tutor)["hwPrompt"], "Мой промт: {title}")
        d = self.ok("POST", "/api/hw-prompt", {"prompt": ""}, tutor)
        self.assertIsNone(d["hwPrompt"])
        self.assertIsNone(self.me(tutor)["hwPrompt"])

    def test_whitespace_resets(self):
        tutor, _ = self.register("tutor")
        self.ok("POST", "/api/hw-prompt", {"prompt": "текст"}, tutor)
        d = self.ok("POST", "/api/hw-prompt", {"prompt": "   \n "}, tutor)
        self.assertIsNone(d["hwPrompt"])

    def test_strip_and_limit(self):
        tutor, _ = self.register("tutor")
        d = self.ok("POST", "/api/hw-prompt", {"prompt": "  текст  "}, tutor)
        self.assertEqual(d["hwPrompt"], "текст")
        self.err("POST", "/api/hw-prompt", 400, {"prompt": "x" * 20001}, tutor)
        self.ok("POST", "/api/hw-prompt", {"prompt": "x" * 20000}, tutor)

    def test_rights(self):
        student, _ = self.register("student")
        self.err("POST", "/api/hw-prompt", 403, {"prompt": "текст"}, student)
        self.err("POST", "/api/hw-prompt", 401, {"prompt": "текст"})

    def test_persists_across_sessions(self):
        tutor, email = self.register("tutor")
        self.ok("POST", "/api/hw-prompt", {"prompt": "мой промт"}, tutor)
        again = self.login(email, "secret123")
        self.assertEqual(self.me(again)["hwPrompt"], "мой промт")

    def test_per_user(self):
        t1, _ = self.register("tutor")
        t2, _ = self.register("tutor")
        self.ok("POST", "/api/hw-prompt", {"prompt": "промт первого"}, t1)
        self.assertIsNone(self.me(t2)["hwPrompt"])


if __name__ == "__main__":
    unittest.main()