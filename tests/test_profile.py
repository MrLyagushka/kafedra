#!/usr/bin/env python3
"""Тесты этапа 4: настройки — личные данные (POST /api/profile).

Переиспользует harness test_api.ApiTestCase (свой server.py на свободном порту,
временная БД). Покрывает: смену имени/email, уникальность email без учёта
регистра (свой в другом регистре — можно, чужой — нельзя), валидацию по
образцу регистрации, смену пароля с подтверждением текущего, неизменность
роли, 401 для анонима, вход новыми данными и отражение изменений в /api/state.

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import unittest

from test_api import ApiTestCase


class TestProfile(ApiTestCase):

    def _profile(self, token, body, code=None):
        if code is None:
            return self.ok("POST", "/api/profile", body, token)
        return self.err("POST", "/api/profile", code, body, token)

    # ---------- имя ----------
    def test_change_name(self):
        tok, _ = self.register()
        d = self._profile(tok, {"name": "Новое Имя"})
        self.assertTrue(d["ok"])
        self.assertEqual(d["user"]["name"], "Новое Имя")
        self.assertEqual(self.me(tok)["name"], "Новое Имя")

    def test_short_name(self):
        tok, _ = self.register()
        for name in ("Я", "", " "):
            self._profile(tok, {"name": name}, 400)
        self.assertEqual(self.me(tok)["name"], "Тест Репетиторов")

    def test_name_trimmed(self):
        tok, _ = self.register()
        d = self._profile(tok, {"name": "  Анна Петрова  "})
        self.assertEqual(d["user"]["name"], "Анна Петрова")

    # ---------- email ----------
    def test_change_email(self):
        tok, email = self.register()
        d = self._profile(tok, {"email": "NewMail@Test.ru"})
        self.assertEqual(d["user"]["email"], "newmail@test.ru")
        self.assertEqual(self.me(tok)["email"], "newmail@test.ru")
        self.login("newmail@test.ru", "secret123")          # вход новым email
        self.err("POST", "/api/login", 401, {"email": email, "pass": "secret123"})

    def test_duplicate_email_other_user(self):
        tok, _ = self.register()
        _, other_email = self.register()
        self._profile(tok, {"email": other_email}, 400)
        self._profile(tok, {"email": other_email.upper()}, 400)  # чужой в другом регистре
        self.assertNotEqual(self.me(tok)["email"], other_email)

    def test_own_email_other_case_allowed(self):
        tok, email = self.register()
        d = self._profile(tok, {"email": email.upper()})
        self.assertEqual(d["user"]["email"], email)

    def test_invalid_email(self):
        tok, _ = self.register()
        for bad in ("plain", "a@b", "a b@c.ru", "@x.ru", "a@b c.ru", ""):
            self._profile(tok, {"email": bad}, 400)

    # ---------- пароль ----------
    def test_change_password(self):
        tok, email = self.register()
        d = self._profile(tok, {"currentPassword": "secret123", "newPassword": "newsecret"})
        self.assertTrue(d["ok"])
        self.me(tok)                                        # сессия осталась валидной
        self.login(email, "newsecret")                      # вход новым паролем
        self.err("POST", "/api/login", 401, {"email": email, "pass": "secret123"})

    def test_wrong_current_password(self):
        tok, email = self.register()
        self._profile(tok, {"currentPassword": "wrongpass", "newPassword": "newsecret"}, 400)
        self.login(email, "secret123")                      # пароль не изменился

    def test_new_password_without_current(self):
        tok, email = self.register()
        self._profile(tok, {"newPassword": "newsecret"}, 400)
        self.login(email, "secret123")

    def test_short_new_password(self):
        tok, email = self.register()
        self._profile(tok, {"currentPassword": "secret123", "newPassword": "12345"}, 400)
        self.login(email, "secret123")

    def test_current_password_alone_not_a_change(self):
        tok, _ = self.register()
        self._profile(tok, {"currentPassword": "secret123"}, 400)

    # ---------- роль ----------
    def test_role_change_forbidden(self):
        tok, _ = self.register("tutor")
        self._profile(tok, {"role": "student"}, 400)
        self._profile(tok, {"name": "Другое Имя", "role": "student"}, 400)
        self.assertEqual(self.me(tok)["role"], "tutor")
        self.assertEqual(self.me(tok)["name"], "Тест Репетиторов")

    def test_same_role_accepted(self):
        tok, _ = self.register("student")
        d = self._profile(tok, {"name": "Ученик Новый", "role": "student"})
        self.assertEqual(d["user"]["role"], "student")

    # ---------- прочее ----------
    def test_anonymous(self):
        self._profile(None, {"name": "Кто-то"}, 401)

    def test_empty_body(self):
        tok, _ = self.register()
        self._profile(tok, {}, 400)

    def test_combined_change(self):
        tok, email = self.register()
        d = self._profile(tok, {"name": "Всё Сразу", "email": "all@test.ru",
                                "currentPassword": "secret123", "newPassword": "newsecret"})
        self.assertEqual(d["user"]["name"], "Всё Сразу")
        self.assertEqual(d["user"]["email"], "all@test.ru")
        self.login("all@test.ru", "newsecret")
        self.err("POST", "/api/login", 401, {"email": email, "pass": "secret123"})

    def test_state_reflects_changes(self):
        sc = self.scenario()
        self._profile(sc.tutor, {"name": "Репетитор Новый", "email": "tutor-new@test.ru"})
        me = self.me(sc.tutor)
        self.assertEqual(me["name"], "Репетитор Новый")
        self.assertEqual(me["email"], "tutor-new@test.ru")
        # ученик видит обновлённые данные репетитора в своём state
        users = self.state(sc.student)["db"]["users"]
        row = next(u for u in users if u["id"] == sc.tutor_id)
        self.assertEqual(row["name"], "Репетитор Новый")
        self.assertEqual(row["email"], "tutor-new@test.ru")


if __name__ == "__main__":
    unittest.main()