#!/usr/bin/env python3
"""Тесты этапа безопасности: рехеш паролей, TTL сессий, rate-limit,
фильтрация /api/state, миграция файлов BLOB→диск, мелкие quirks.

Переиспользует harness test_api.ApiTestCase (свой server.py на класс).
Прямые записи в SQLite делаются во временную БД класса (не в kafedra.db репо).

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import hashlib
import os
import sqlite3
import time

from test_api import ApiTestCase, _b64, _future_date, _legacy_hash

from kafedra.db import init_db


def _db(db_path):
    c = sqlite3.connect(db_path, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def _old_sha256(pw, salt="deadbeefdeadbeef"):
    return salt + "$" + hashlib.sha256((salt + pw).encode()).hexdigest()


class TestPasswordRehash(ApiTestCase):

    def _stored_pass(self, email):
        c = _db(self.db_path)
        try:
            return c.execute("SELECT pass FROM users WHERE email=?", (email,)).fetchone()[0]
        finally:
            c.close()

    def _set_pass(self, email, value):
        c = _db(self.db_path)
        try:
            c.execute("UPDATE users SET pass=? WHERE email=?", (value, email))
            c.commit()
        finally:
            c.close()

    def test_old_sha256_accepted_and_upgraded(self):
        _, email = self.register("tutor", pw="secret123")
        self._set_pass(email, _old_sha256("secret123"))
        token = self.login(email, "secret123")  # старый формат принимается
        self.assertEqual(self.me(token)["email"], email)
        self.assertTrue(self._stored_pass(email).startswith("pbkdf2$"))  # и обновляется
        self.login(email, "secret123")  # повторный вход с новым хешем
        self.err("POST", "/api/login", 401, {"email": email, "pass": "wrong-pass"})

    def test_legacy_upgraded_to_pbkdf2(self):
        _, email = self.register("student", pw="oldpass9")
        self._set_pass(email, "legacy:" + _legacy_hash("oldpass9"))
        self.login(email, "oldpass9")
        self.assertTrue(self._stored_pass(email).startswith("pbkdf2$"))
        self.login(email, "oldpass9")

    def test_new_format_not_rehashed(self):
        _, email = self.register("tutor", pw="secret123")
        before = self._stored_pass(email)
        self.assertTrue(before.startswith("pbkdf2$"))
        self.login(email, "secret123")
        self.assertEqual(self._stored_pass(email), before)


class TestSessionTTL(ApiTestCase):

    def test_new_session_has_expiry(self):
        token, _ = self.register("tutor")
        c = _db(self.db_path)
        try:
            row = c.execute("SELECT expires_at FROM sessions WHERE token=?", (token,)).fetchone()
        finally:
            c.close()
        self.assertIsNotNone(row["expires_at"])
        self.assertGreater(row["expires_at"], int(time.time() * 1000))

    def test_expired_token_401_and_cleaned(self):
        token, _ = self.register("tutor")
        c = _db(self.db_path)
        try:
            c.execute("UPDATE sessions SET expires_at=? WHERE token=?",
                      (int(time.time() * 1000) - 1000, token))
            c.commit()
        finally:
            c.close()
        self.err("GET", "/api/state", 401, token=token)
        c = _db(self.db_path)
        try:
            self.assertIsNone(c.execute("SELECT 1 FROM sessions WHERE token=?", (token,)).fetchone())
        finally:
            c.close()


class TestRateLimit(ApiTestCase):
    """Отдельный процесс сервера: series запросов не влияет на другие классы."""

    def test_login_flood_429(self):
        statuses = []
        for _ in range(130):  # лимит 120/мин на IP (login+register+demo суммарно)
            st, data, _ = self.req("POST", "/api/login", {"email": "x@y.ru", "pass": "bad"})
            statuses.append(st)
            if st == 429:
                self.assertIsInstance(data, dict)
                self.assertIn("error", data)
        self.assertEqual(statuses[0], 401)
        self.assertIn(429, statuses)
        self.assertEqual(statuses.count(429), 10)
        # общий счётчик: register тоже ограничен в том же окне
        st, data, _ = self.req("POST", "/api/register",
                               {"name": "Имя Фамилия", "email": "z@y.ru", "pass": "secret123", "role": "tutor"})
        self.assertEqual(st, 429)
        self.assertIn("error", data)


class TestStateIsolation(ApiTestCase):

    def test_unrelated_users_invisible(self):
        a, b = self.scenario(), self.scenario()
        for sc in (a, b):
            self.mk_lesson(sc)
            hid = self.mk_hw(sc)
            self.submit(sc, hid, "ответ " + sc.course)
        a_users = {a.tutor_id, a.student_id}
        for token in (a.tutor, a.student):
            db = self.state(token)["db"]
            self.assertEqual({u["id"] for u in db["users"]}, a_users)
            self.assertNotIn(b.tutor_email, [u["email"] for u in db["users"]])
            self.assertNotIn(b.student_email, [u["email"] for u in db["users"]])
            self.assertEqual({c["id"] for c in db["courses"]}, {a.course})
            self.assertEqual({l["courseId"] for l in db["lessons"]}, {a.course})
            self.assertEqual({h["courseId"] for h in db["homeworks"]}, {a.course})
            self.assertEqual({s["studentId"] for s in db["submissions"]}, {a.student_id})
            self.assertTrue(all(n["userId"] == self.me(token)["id"] for n in db["notifications"]))
        # легитимные участники видят друг друга
        self.assertIn(a.student_email, [u["email"] for u in self.state(a.tutor)["db"]["users"]])
        self.assertIn(a.tutor_email, [u["email"] for u in self.state(a.student)["db"]["users"]])

    def test_personalized_hw_and_foreign_sub_hidden(self):
        sc = self.scenario()
        s2, s2_email = self.register("student")
        self.join(s2, sc.code)
        hid_all = self.mk_hw(sc)
        hid_pers = self.mk_hw(sc, studentId=sc.student_id)
        self.submit(sc, hid_all, "ответ ученика 2", token=s2)
        db1 = self.state(sc.student)["db"]
        self.assertIsNotNone(self.find(db1["homeworks"], id=hid_pers))
        self.assertIsNone(self.find(db1["submissions"], studentId=self.me(s2)["id"]))
        self.assertNotIn(s2_email, [u["email"] for u in db1["users"]])
        db2 = self.state(s2)["db"]
        self.assertIsNone(self.find(db2["homeworks"], id=hid_pers))
        self.assertIsNotNone(self.find(db2["homeworks"], id=hid_all))


class TestFileMigration(ApiTestCase):

    def _uploads(self):
        return os.path.join(os.path.dirname(self.db_path), "uploads")

    def test_new_uploads_on_disk_and_download(self):
        sc = self.scenario()
        blob = b"disk-file-content\x00\x01"
        hid = self.mk_hw(sc, files=[{"name": "мат.bin", "mime": "application/octet-stream",
                                     "data": _b64(blob)}])
        hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        fid = hw["files"][0]["id"]
        c = _db(self.db_path)
        try:
            row = c.execute("SELECT storage, data FROM files WHERE id=?", (fid,)).fetchone()
        finally:
            c.close()
        self.assertEqual(row["storage"], "disk")
        self.assertEqual(len(row["data"]), 0)
        with open(os.path.join(self._uploads(), fid), "rb") as f:
            self.assertEqual(f.read(), blob)
        st, data, _ = self.req("GET", f"/api/files/{fid}?token={sc.student}")
        self.assertEqual(st, 200)
        self.assertEqual(data, blob)

    def test_blob_migrated_and_download_roundtrip(self):
        sc = self.scenario()
        blob = b"legacy-blob-roundtrip"
        hid = self.mk_hw(sc, files=[{"name": "старый.bin", "data": _b64(blob)}])
        hw = self.find(self.state(sc.tutor)["db"]["homeworks"], id=hid)
        fid = hw["files"][0]["id"]
        # имитируемlegacy-строку: BLOB в SQLite, файла на диске нет
        c = _db(self.db_path)
        try:
            c.execute("UPDATE files SET storage='blob', data=? WHERE id=?", (blob, fid))
            c.commit()
        finally:
            c.close()
        os.unlink(os.path.join(self._uploads(), fid))
        init_db(self.db_path)  # миграция при старте (идемпотентная)
        c = _db(self.db_path)
        try:
            row = c.execute("SELECT storage, data FROM files WHERE id=?", (fid,)).fetchone()
        finally:
            c.close()
        self.assertEqual(row["storage"], "disk")
        self.assertEqual(len(row["data"]), 0)
        st, data, _ = self.req("GET", f"/api/files/{fid}", token=sc.student)
        self.assertEqual(st, 200)
        self.assertEqual(data, blob)
        # повторная миграция не трогает мигрированную строку
        mtime = os.path.getmtime(os.path.join(self._uploads(), fid))
        init_db(self.db_path)
        self.assertEqual(os.path.getmtime(os.path.join(self._uploads(), fid)), mtime)
        st, data, _ = self.req("GET", f"/api/files/{fid}", token=sc.tutor)
        self.assertEqual((st, data), (200, blob))


class TestDemoRace(ApiTestCase):

    def test_parallel_demo_seeds_once(self):
        # два одновременных демо-входа: сид не должен падать на UNIQUE email
        import threading
        results = {}

        def demo(role):
            results[role] = self.req("POST", "/api/demo", {"role": role})

        threads = [threading.Thread(target=demo, args=(r,)) for r in ("tutor", "student")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for role in ("tutor", "student"):
            st, data, _ = results[role]
            self.assertEqual(st, 200, f"demo {role}: {data!r}")
            self.assertIn("token", data)
        db = self.state(results["tutor"][1]["token"])["db"]
        self.assertEqual(len([c for c in db["courses"] if c["code"] == "MATH24"]), 1)


class TestQuirks(ApiTestCase):

    def test_series_count_zero_400(self):
        sc = self.scenario()
        self.err("POST", "/api/lessons", 400,
                 {"courseId": sc.course, "studentId": sc.student_id, "date": _future_date(),
                  "time": "17:00", "topic": "Тема",
                  "series": {"weekdays": [{"weekday": 0, "time": "17:00"}], "count": 0}}, sc.tutor)

    def test_logout_without_token_401(self):
        self.err("POST", "/api/logout", 401, {})

    def test_hw_bad_due_400(self):
        sc = self.scenario()
        for due in ("2027-02-30T20:00", "2027-01-15T25:00", "not-a-date", "2027-13-01T20:00"):
            self.err("POST", "/api/homeworks", 400,
                     {"courseId": sc.course, "title": "t", "desc": "d", "due": due}, sc.tutor)

    def test_remove_student_purges_submission_files(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "ответ", addFiles=[{"name": "работа.bin", "data": _b64(b"sub-file")}])
        sub = self.get_sub(sc.tutor, hid, sc.student_id)
        fid = sub["files"][0]["id"]
        path = os.path.join(os.path.dirname(self.db_path), "uploads", fid)
        self.assertTrue(os.path.isfile(path))
        self.ok("POST", "/api/remove-student",
                {"courseId": sc.course, "studentId": sc.student_id}, sc.tutor)
        c = _db(self.db_path)
        try:
            self.assertIsNone(c.execute("SELECT 1 FROM files WHERE id=?", (fid,)).fetchone())
        finally:
            c.close()
        self.assertFalse(os.path.exists(path))

    def test_submit_remove_file_purges_disk(self):
        sc = self.scenario()
        hid = self.mk_hw(sc)
        self.submit(sc, hid, "v1", addFiles=[{"name": "мой.txt", "data": _b64(b"mine")}])
        sub = self.get_sub(sc.tutor, hid, sc.student_id)
        fid = sub["files"][0]["id"]
        path = os.path.join(os.path.dirname(self.db_path), "uploads", fid)
        self.assertTrue(os.path.isfile(path))
        self.submit(sc, hid, "v2", removeFileIds=[fid])
        self.assertFalse(os.path.exists(path))
