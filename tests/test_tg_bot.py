#!/usr/bin/env python3
"""Тесты Telegram-бота уведомлений (kafedra/tg.py + API привязки).

HTTP-часть (harness test_api.ApiTestCase): личный код ученика в /api/state,
/api/tg-code-regen, /api/tg-unlink, in-app порог «0» в run_paid_alerts,
сброс TG-порогов при изменении paid.
Юнит-часть: команды бота и таймер событий на временной БД; Telegram API
подменён фейком (сеть не используется). Покрыты: привязка/перепривязка,
кнопки режима, due24-окно, ежедневная просрочка в 12:00 до сдачи,
черновики «Никому» и архивные курсы, пороги оплаты 1/<=0 однократно,
несколько чатов одного ученика, 403 → удаление привязки.

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import datetime
import os
import sqlite3
import tempfile
import types
import unittest

from test_api import ApiTestCase

from kafedra import config, tg
from kafedra.db import conn, init_db
from kafedra.helpers import now_ms, uid


def _past_date(days=1):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


# ---------------------------------------------------------------------------
# HTTP: код ученика, regen/unlink, in-app порог 0, сброс tg_sent
# ---------------------------------------------------------------------------
class TestTgApi(ApiTestCase):

    def _sc(self):
        tutor, _ = self.register("tutor")
        student, _ = self.register("student")
        tutor_id, student_id = self.me(tutor)["id"], self.me(student)["id"]
        self.ok("POST", "/api/join", {"code": self.me(tutor)["tutorCode"]}, student)
        cid, code = self.mk_course(tutor)
        self.join(student, code)
        return types.SimpleNamespace(tutor=tutor, student=student, tutor_id=tutor_id,
                                     student_id=student_id, course=cid, code=code)

    def _link(self, sc):
        return self.find(self.state(sc.tutor)["db"]["links"],
                         tutorId=sc.tutor_id, studentId=sc.student_id)

    def _db(self):
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        return c

    # ---------- код в state ----------
    def test_student_state_has_tg_code(self):
        sc = self._sc()
        me = self.me(sc.student)
        self.assertEqual(len(me["tgCode"]), 6)
        self.assertIsNone(me["tgBot"])  # сервер без токена — бот выключен
        self.assertEqual(me["tgLinks"], [])
        # репетитор тоже имеет личный код TG (привязка в режим tutor)
        tme = self.me(sc.tutor)
        self.assertEqual(len(tme["tgCode"]), 6)
        self.assertIsNone(tme["tgBot"])
        self.assertEqual(tme["tgLinks"], [])

    def test_legacy_student_gets_code_lazily(self):
        sc = self._sc()
        c = self._db()
        c.execute("UPDATE users SET tg_code=NULL WHERE id=?", (sc.student_id,))
        c.commit(); c.close()
        me = self.me(sc.student)
        self.assertEqual(len(me["tgCode"]), 6)
        self.assertEqual(self.me(sc.student)["tgCode"], me["tgCode"])  # стабилен

    def test_legacy_tutor_gets_code_lazily(self):
        sc = self._sc()
        c = self._db()
        c.execute("UPDATE users SET tg_code=NULL WHERE id=?", (sc.tutor_id,))
        c.commit(); c.close()
        me = self.me(sc.tutor)
        self.assertEqual(len(me["tgCode"]), 6)
        self.assertEqual(self.me(sc.tutor)["tgCode"], me["tgCode"])  # стабилен

    # ---------- regen ----------
    def test_regen_new_code(self):
        sc = self._sc()
        old = self.me(sc.student)["tgCode"]
        d = self.ok("POST", "/api/tg-code-regen", {}, sc.student)
        self.assertTrue(d["ok"])
        self.assertNotEqual(d["tgCode"], old)
        self.assertEqual(self.me(sc.student)["tgCode"], d["tgCode"])

    def test_regen_rights(self):
        sc = self._sc()
        old = self.me(sc.tutor)["tgCode"]
        d = self.ok("POST", "/api/tg-code-regen", {}, sc.tutor)
        self.assertNotEqual(d["tgCode"], old)
        self.assertEqual(self.me(sc.tutor)["tgCode"], d["tgCode"])
        self.err("POST", "/api/tg-code-regen", 401, {})

    # ---------- unlink ----------
    def _insert_tg_link(self, student_id, chat_id=111, mode="parent"):
        lid = uid()
        c = self._db()
        c.execute("INSERT INTO tg_links(id,chat_id,student_id,mode,name,created_at) VALUES(?,?,?,?,?,?)",
                  (lid, chat_id, student_id, mode, "Мама", now_ms()))
        c.commit(); c.close()
        return lid

    def test_unlink_own(self):
        sc = self._sc()
        lid = self._insert_tg_link(sc.student_id)
        self.assertEqual(len(self.me(sc.student)["tgLinks"]), 1)
        self.ok("POST", "/api/tg-unlink", {"linkId": lid}, sc.student)
        self.assertEqual(self.me(sc.student)["tgLinks"], [])

    def test_tutor_unlink_own(self):
        sc = self._sc()
        lid = self._insert_tg_link(sc.tutor_id, chat_id=222, mode="tutor")
        links = self.me(sc.tutor)["tgLinks"]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["mode"], "tutor")
        self.ok("POST", "/api/tg-unlink", {"linkId": lid}, sc.tutor)
        self.assertEqual(self.me(sc.tutor)["tgLinks"], [])

    def test_unlink_rights_and_404(self):
        sc = self._sc()
        lid = self._insert_tg_link(sc.student_id)
        # чужой чат (ученика) репетитору не виден и не отключается
        self.err("POST", "/api/tg-unlink", 404, {"linkId": lid}, sc.tutor)
        self.err("POST", "/api/tg-unlink", 404, {"linkId": "nope"}, sc.student)
        other, _ = self.register("student")
        self.err("POST", "/api/tg-unlink", 404, {"linkId": lid}, other)

    # ---------- in-app порог 0 ----------
    def test_paid_zero_alert_both_once(self):
        sc = self._sc()
        self.ok("POST", "/api/students/paid", {"studentId": sc.student_id, "paid": 1}, sc.tutor)
        self.mk_lesson(sc, date=_past_date(1), time_="10:00")
        for tok in (sc.tutor, sc.student):
            self.state(tok)  # run_paid_alerts
            self.assertTrue(self.has_notif(tok, kind="paid", contains="закончились"))
            self.state(tok)
            ns = [n for n in self.notifs(tok) if "закончились" in n["text"]]
            self.assertEqual(len(ns), 1)  # однократно на цикл

    def test_paid_zero_reset_on_change(self):
        sc = self._sc()
        self.ok("POST", "/api/students/paid", {"studentId": sc.student_id, "paid": 1}, sc.tutor)
        self.mk_lesson(sc, date=_past_date(1), time_="10:00")
        self.state(sc.student)
        self.ok("POST", "/api/students/paid", {"studentId": sc.student_id, "paid": 5}, sc.tutor)
        self.ok("POST", "/api/students/paid", {"studentId": sc.student_id, "paid": 1}, sc.tutor)
        self.state(sc.student)
        ns = [n for n in self.notifs(sc.student) if "закончились" in n["text"]]
        self.assertEqual(len(ns), 2)

    def test_paid_negative_is_zero_threshold(self):
        sc = self._sc()
        self.ok("POST", "/api/students/paid", {"studentId": sc.student_id, "paid": 0}, sc.tutor)
        self.mk_lesson(sc, date=_past_date(1), time_="10:00")
        self.state(sc.student)
        self.assertTrue(self.has_notif(sc.student, kind="paid", contains="закончились"))

    def test_set_paid_clears_tg_sent(self):
        sc = self._sc()
        link = self._link(sc)
        c = self._db()
        c.execute("INSERT INTO tg_sent VALUES(?,?)", (f"paid:{link['id']}:111:1", now_ms()))
        c.execute("INSERT INTO tg_sent VALUES(?,?)", ("due24:hw:111", now_ms()))
        c.commit(); c.close()
        self.ok("POST", "/api/students/paid", {"studentId": sc.student_id, "paid": 7}, sc.tutor)
        c = self._db()
        keys = [r["key"] for r in c.execute("SELECT key FROM tg_sent")]
        c.close()
        self.assertEqual(keys, ["due24:hw:111"])


# ---------------------------------------------------------------------------
# Юнит: команды бота и таймер событий (фейковый Telegram API)
# ---------------------------------------------------------------------------
class TgFake:
    """Подмена tg.api: пишет вызовы, sendMessage отвечает message_id."""

    def __init__(self):
        self.calls = []
        self.fail_send = None

    def __call__(self, token, method, **params):
        self.calls.append((method, params))
        if method == "sendMessage" and self.fail_send:
            raise self.fail_send
        return {"message_id": 1}

    def texts(self, chat_id=None):
        return [p["text"] for m, p in self.calls
                if m == "sendMessage" and (chat_id is None or p["chat_id"] == chat_id)]


class TestTgBot(unittest.TestCase):

    def test_lesson_reminder_to_student_and_tutor_only(self):
        lid = uid()
        self.c.execute("INSERT INTO lessons(id,course_id,student_id,date,time,duration,topic)"
                       " VALUES(?,?,?,'2030-05-10','15:00',60,'Дроби')",
                       (lid, self.course, self.student))
        self.c.execute("INSERT INTO lesson_students VALUES(?,?)", (lid, self.student))
        self._chat(1, "student")
        self._chat(2, "parent")
        self._chat(3, "tutor", student=self.tutor)
        for _ in range(2):  # второй тик не дублирует
            tg.run_tg_events(self.c, "t", datetime.datetime(2030, 5, 10, 12, 30))
        sent = self.c.execute("SELECT key FROM tg_sent WHERE key LIKE 'remind:%'").fetchall()
        self.assertEqual(sorted(r["key"].split(":")[1] for r in sent), ["1", "3"])


    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db", prefix="kafedra_tg_test_")
        os.close(fd)
        init_db(self.db_path)
        self.c = conn(self.db_path)
        self.fake = TgFake()
        self._api, tg.api = tg.api, self.fake
        self._url, config.SITE_URL = config.SITE_URL, ""
        self.tutor = self._user("tutor", "Анна Репетитор")
        self.student = self._user("student", "Иван Ученик", tg_code="STUD01")
        self.course = self._course()
        self.c.execute("INSERT INTO enrollments VALUES(?,?,?,?,NULL,NULL)",
                       (uid(), self.course, self.student, now_ms()))
        self.tl = uid()
        self.c.execute("INSERT INTO teacher_links(id,tutor_id,student_id,created_at,paid) VALUES(?,?,?,?,NULL)",
                       (self.tl, self.tutor, self.student, now_ms()))
        self.c.commit()

    def tearDown(self):
        tg.api = self._api
        config.SITE_URL = self._url
        self.c.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.db_path + suffix)
            except FileNotFoundError:
                pass

    def _user(self, role, name, tg_code=None):
        id_ = uid()
        self.c.execute("INSERT INTO users(id,name,email,pass,role,created_at,tutor_code,tg_code)"
                       " VALUES(?,?,?,?,?,?,?,?)",
                       (id_, name, f"{id_}@t.ru", "x", role, now_ms(),
                        uid() if role == "tutor" else None, tg_code))
        return id_

    def _course(self, archived=0):
        id_ = uid()
        self.c.execute("INSERT INTO courses(id,tutor_id,title,subject,descr,code,created_at,archived)"
                       " VALUES(?,?,?,?,?,?,?,?)",
                       (id_, self.tutor, "Математика", "Математика", "", uid(), now_ms(), archived))
        return id_

    def _hw(self, due, student_id=None, course=None, hw_students=()):
        id_ = uid()
        self.c.execute("INSERT INTO homeworks(id,course_id,title,descr,due,student_id,created_at,kind,allow_edit)"
                       " VALUES(?,?,?,?,?,?,?,'text','until_grade')",
                       (id_, course or self.course, "Вариант №7", "", due, student_id, now_ms()))
        for sid in hw_students:
            self.c.execute("INSERT INTO hw_students VALUES(?,?)", (id_, sid))
        return id_

    def _chat(self, chat_id, mode, student=None):
        self.c.execute("INSERT INTO tg_links(id,chat_id,student_id,mode,name,created_at) VALUES(?,?,?,?,?,?)",
                       (uid(), chat_id, student or self.student, mode, "Чат", now_ms()))
        self.c.commit()

    def _msg(self, chat_id, text, first_name="Мама"):
        return {"update_id": 1, "message": {
            "chat": {"id": chat_id}, "from": {"id": chat_id, "first_name": first_name},
            "text": text}}

    def _tick(self, now=None):
        tg.run_tg_events(self.c, "TOKEN", now=now)
        self.c.commit()

    # ---------- команды ----------
    def test_start_no_code(self):
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/start"))
        self.assertIn("/start КОД", self.fake.texts()[0])
        self.assertIsNone(self.c.execute("SELECT 1 FROM tg_links").fetchone())

    def test_start_bad_code(self):
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/start WRONG"))
        self.assertIn("Код не найден", self.fake.texts()[0])

    def test_start_binds_and_mode_buttons(self):
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/start stud01"))  # регистр не важен
        row = self.c.execute("SELECT * FROM tg_links WHERE chat_id=1").fetchone()
        self.assertEqual(row["student_id"], self.student)
        self.assertIsNone(row["mode"])
        self.assertEqual(row["name"], "Мама")
        self.assertIn("reply_markup", self.fake.calls[-1][1])
        # кнопка «Я родитель»
        cb = {"update_id": 2, "callback_query": {
            "id": "cb1", "data": "mode:parent",
            "message": {"chat": {"id": 1}, "message_id": 1}}}
        tg.handle_update(self.c, "TOKEN", cb)
        self.assertEqual(self.c.execute("SELECT mode FROM tg_links WHERE chat_id=1").fetchone()[0], "parent")
        methods = [m for m, _ in self.fake.calls]
        self.assertIn("answerCallbackQuery", methods)
        self.assertIn("editMessageText", methods)

    def test_rebind_resets_mode(self):
        self._chat(1, "student")
        other = self._user("student", "Пётр Другой", tg_code="OTHER1")
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/start OTHER1"))
        row = self.c.execute("SELECT * FROM tg_links WHERE chat_id=1").fetchone()
        self.assertEqual(row["student_id"], other)
        self.assertIsNone(row["mode"])

    def test_mode_stop_help(self):
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/mode"))
        self.assertIn("Сначала привяжитесь", self.fake.texts()[0])
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/stop"))
        self.assertIn("Привязки нет", self.fake.texts()[-1])
        self._chat(1, "parent")
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/mode"))
        self.assertIn("reply_markup", self.fake.calls[-1][1])
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/stop"))
        self.assertIsNone(self.c.execute("SELECT 1 FROM tg_links WHERE chat_id=1").fetchone())
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/help"))
        self.assertIn("/start КОД", self.fake.texts()[-1])

    # ---------- ученик: дедлайны ----------
    def test_due24_window_once(self):
        now = datetime.datetime(2026, 12, 18, 10, 0)
        self._hw("2026-12-18T20:00")  # через 10 ч
        self._chat(1, "student")
        self._tick(now)
        self.assertEqual(len(self.fake.texts()), 1)
        self.assertIn("Дедлайн через 24 часа", self.fake.texts()[0])
        self.assertIn("Вариант №7", self.fake.texts()[0])
        self._tick(now)  # повторно не шлём
        self.assertEqual(len(self.fake.texts()), 1)

    def test_due24_too_early(self):
        now = datetime.datetime(2026, 12, 18, 10, 0)
        self._hw("2026-12-20T20:00")  # > 24 ч
        self._chat(1, "student")
        self._tick(now)
        self.assertEqual(self.fake.texts(), [])

    def test_overdue_daily_at_noon_until_submitted(self):
        hw = self._hw("2026-12-17T20:00")
        self._chat(1, "student")
        self._tick(datetime.datetime(2026, 12, 18, 11, 59))  # до 12:00 — молчим
        self.assertEqual(self.fake.texts(), [])
        self._tick(datetime.datetime(2026, 12, 18, 12, 0))
        self.assertEqual(len(self.fake.texts()), 1)
        self.assertIn("Несданное ДЗ", self.fake.texts()[0])
        self._tick(datetime.datetime(2026, 12, 18, 18, 0))  # тот же день — молчим
        self.assertEqual(len(self.fake.texts()), 1)
        self._tick(datetime.datetime(2026, 12, 19, 12, 0))  # следующий день — снова
        self.assertEqual(len(self.fake.texts()), 2)
        self.c.execute("INSERT INTO submissions(id,hw_id,student_id,text,submitted_at,edits)"
                       " VALUES(?,?,?,?,?,0)", (uid(), hw, self.student, "ответ", now_ms()))
        self.c.commit()
        self._tick(datetime.datetime(2026, 12, 20, 12, 0))  # сдано — стоп
        self.assertEqual(len(self.fake.texts()), 2)

    def test_draft_none_and_archived_skipped(self):
        now = datetime.datetime(2026, 12, 18, 13, 0)
        self._hw("2026-12-17T20:00", student_id="none")  # черновик «Никому»
        archived = self._course(archived=1)
        self._hw("2026-12-17T20:00", course=archived)
        self._chat(1, "student")
        self._tick(now)
        self.assertEqual(self.fake.texts(), [])

    def test_hw_students_targeting(self):
        now = datetime.datetime(2026, 12, 18, 13, 0)
        other = self._user("student", "Пётр", tg_code="OTHER1")
        self._hw("2026-12-17T20:00", student_id="none", hw_students=[self.student])
        self._chat(1, "student")
        self._chat(2, "student", student=other)  # не в hw_students
        self._tick(now)
        self.assertEqual(len(self.fake.texts(1)), 1)
        self.assertEqual(self.fake.texts(2), [])

    def test_site_link_in_text(self):
        config.SITE_URL = "https://kafedra.example.ru"
        self._hw("2026-12-17T20:00")
        self._chat(1, "student")
        self._tick(datetime.datetime(2026, 12, 18, 12, 0))
        self.assertIn("https://kafedra.example.ru", self.fake.texts()[0])

    # ---------- родитель: оплата ----------
    def _set_paid(self, paid):
        self.c.execute("UPDATE teacher_links SET paid=? WHERE id=?", (paid, self.tl))
        self.c.commit()

    def test_parent_paid_one_and_zero_once(self):
        self._chat(1, "parent")
        self._set_paid(1)
        self._tick()
        self.assertEqual(len(self.fake.texts()), 1)
        self.assertIn("осталось 1 оплаченное занятие", self.fake.texts()[0])
        self._tick()
        self.assertEqual(len(self.fake.texts()), 1)
        self._set_paid(0)
        self._tick()
        self.assertEqual(len(self.fake.texts()), 2)
        self.assertIn("закончились оплаченные занятия", self.fake.texts()[1])
        self.assertIn("оплатите абонемент", self.fake.texts()[1])
        self._tick()
        self.assertEqual(len(self.fake.texts()), 2)

    def test_parent_paid_reset_on_change(self):
        self._chat(1, "parent")
        self._set_paid(1)
        self._tick()
        # имитация set_paid: сброс TG-порогов связи
        self.c.execute("DELETE FROM tg_sent WHERE key LIKE 'paid:' || ? || ':%'", (self.tl,))
        self._set_paid(5)
        self.c.commit()
        self._set_paid(1)
        self._tick()
        self.assertEqual(len(self.fake.texts()), 2)

    def test_parent_paid_null_silent(self):
        self._chat(1, "parent")
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    def test_parent_no_threshold_three(self):
        self._chat(1, "parent")
        self._set_paid(3)
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    # ---------- несколько чатов и режимы ----------
    def test_two_chats_independent(self):
        self._chat(1, "parent")
        self._chat(2, "parent")
        self._set_paid(1)
        self._tick()
        self.assertEqual(len(self.fake.texts(1)), 1)
        self.assertEqual(len(self.fake.texts(2)), 1)

    def test_mode_null_gets_nothing(self):
        self._chat(1, None)
        self._set_paid(1)
        self._hw("2026-12-17T20:00")
        self._tick(datetime.datetime(2026, 12, 18, 12, 0))
        self.assertEqual(self.fake.texts(), [])

    def test_student_mode_no_paid(self):
        self._chat(1, "student")
        self._set_paid(0)
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    # ---------- блокировка бота ----------
    def test_403_removes_link(self):
        self._chat(1, "parent")
        self._set_paid(1)
        self.fake.fail_send = tg.TgError("Forbidden: bot was blocked by the user", 403)
        self._tick()
        self.assertIsNone(self.c.execute("SELECT 1 FROM tg_links WHERE chat_id=1").fetchone())

    def test_send_failure_not_marked(self):
        self._chat(1, "parent")
        self._set_paid(1)
        self.fake.fail_send = tg.TgError("network down")
        self._tick()
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM tg_sent").fetchone()[0], 0)
        self.fake.fail_send = None
        self.fake.calls.clear()
        self._tick()  # повторится на следующем тике
        self.assertEqual(len(self.fake.texts()), 1)


if __name__ == "__main__":
    unittest.main()
