#!/usr/bin/env python3
"""Telegram-бот: привязка репетитора и его события (режим tutor).

Юнит-часть (фейковый Telegram API, временная БД): /start КОД репетитора
сразу в режим tutor без кнопок, /mode фиксирован, перепривязка в обе
стороны, пороги оплаты 3/1/0 однократно на цикл и сброс при пополнении,
сдачи ДЗ только после привязки чата (ключ на попытку, повторная сдача),
архивные курсы и чужие курсы не шлются, несколько чатов независимы.

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import datetime
import os
import tempfile
import unittest

from test_tg_bot import TgFake

from kafedra import config, tg
from kafedra.db import conn, init_db
from kafedra.helpers import now_ms, uid


class TestTgTutor(unittest.TestCase):

    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db", prefix="kafedra_tgt_test_")
        os.close(fd)
        init_db(self.db_path)
        self.c = conn(self.db_path)
        self.fake = TgFake()
        self._api, tg.api = tg.api, self.fake
        self._url, config.SITE_URL = config.SITE_URL, ""
        self.tutor = self._user("tutor", "Анна Репетитор", tg_code="TUT001")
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

    def _course(self, archived=0, tutor=None):
        id_ = uid()
        self.c.execute("INSERT INTO courses(id,tutor_id,title,subject,descr,code,created_at,archived)"
                       " VALUES(?,?,?,?,?,?,?,?)",
                       (id_, tutor or self.tutor, "Математика", "Математика", "", uid(), now_ms(), archived))
        return id_

    def _hw(self, course=None):
        id_ = uid()
        self.c.execute("INSERT INTO homeworks(id,course_id,title,descr,due,student_id,created_at,kind,allow_edit)"
                       " VALUES(?,?,?,?,?,?,?,'text','until_grade')",
                       (id_, course or self.course, "Вариант №7", "", "2030-01-01T20:00", None, now_ms()))
        return id_

    def _sub(self, hw, submitted_at=None, edits=0, student=None):
        id_ = uid()
        self.c.execute("INSERT INTO submissions(id,hw_id,student_id,text,submitted_at,edits)"
                       " VALUES(?,?,?,?,?,?)",
                       (id_, hw, student or self.student, "ответ",
                        submitted_at if submitted_at is not None else now_ms(), edits))
        self.c.commit()
        return id_

    def _chat(self, chat_id, mode="tutor", user=None, created_at=None):
        self.c.execute("INSERT INTO tg_links(id,chat_id,student_id,mode,name,created_at) VALUES(?,?,?,?,?,?)",
                       (uid(), chat_id, user or self.tutor, mode, "Чат",
                        created_at if created_at is not None else now_ms()))
        self.c.commit()

    def _msg(self, chat_id, text, first_name="Анна"):
        return {"update_id": 1, "message": {
            "chat": {"id": chat_id}, "from": {"id": chat_id, "first_name": first_name},
            "text": text}}

    def _tick(self):
        tg.run_tg_events(self.c, "TOKEN")
        self.c.commit()

    def _set_paid(self, paid):
        self.c.execute("UPDATE teacher_links SET paid=? WHERE id=?", (paid, self.tl))
        self.c.commit()

    # ---------- привязка ----------
    def test_start_tutor_code_fixed_mode(self):
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/start tut001"))
        row = self.c.execute("SELECT * FROM tg_links WHERE chat_id=1").fetchone()
        self.assertEqual(row["student_id"], self.tutor)
        self.assertEqual(row["mode"], "tutor")
        self.assertNotIn("reply_markup", self.fake.calls[-1][1])
        self.assertIn("репетитору", self.fake.texts()[0])

    def test_mode_fixed_for_tutor(self):
        self._chat(1)
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/mode"))
        self.assertIn("фиксирован", self.fake.texts()[0])
        self.assertNotIn("reply_markup", self.fake.calls[-1][1])
        # кнопка режима (если пришла) игнорируется
        cb = {"update_id": 2, "callback_query": {
            "id": "cb1", "data": "mode:parent",
            "message": {"chat": {"id": 1}, "message_id": 1}}}
        tg.handle_update(self.c, "TOKEN", cb)
        self.assertEqual(self.c.execute("SELECT mode FROM tg_links WHERE chat_id=1").fetchone()[0], "tutor")

    def test_rebind_student_chat_to_tutor_and_back(self):
        self._chat(1, mode="student", user=self.student)
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/start TUT001"))
        row = self.c.execute("SELECT * FROM tg_links WHERE chat_id=1").fetchone()
        self.assertEqual(row["student_id"], self.tutor)
        self.assertEqual(row["mode"], "tutor")
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/start STUD01"))
        row = self.c.execute("SELECT * FROM tg_links WHERE chat_id=1").fetchone()
        self.assertEqual(row["student_id"], self.student)
        self.assertIsNone(row["mode"])
        self.assertIn("reply_markup", self.fake.calls[-1][1])

    def test_stop_tutor(self):
        self._chat(1)
        tg.handle_update(self.c, "TOKEN", self._msg(1, "/stop"))
        self.assertIsNone(self.c.execute("SELECT 1 FROM tg_links WHERE chat_id=1").fetchone())

    # ---------- оплата: 3/1/0 ----------
    def test_tutor_paid_three_once(self):
        self._chat(1)
        self._set_paid(3)
        self._tick()
        self.assertEqual(len(self.fake.texts()), 1)
        self.assertIn("осталось 3 оплаченных занятия", self.fake.texts()[0])
        self.assertIn("Иван Ученик", self.fake.texts()[0])
        self._tick()
        self.assertEqual(len(self.fake.texts()), 1)

    def test_tutor_paid_one_and_zero(self):
        self._chat(1)
        self._set_paid(1)
        self._tick()
        self.assertIn("осталось 1 оплаченное занятие", self.fake.texts()[0])
        self._set_paid(0)
        self._tick()
        self.assertIn("закончились оплаченные занятия", self.fake.texts()[1])
        self.assertIn("напомните об оплате", self.fake.texts()[1])
        self._tick()
        self.assertEqual(len(self.fake.texts()), 2)

    def test_tutor_paid_two_silent(self):
        self._chat(1)
        self._set_paid(2)
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    def test_tutor_paid_reset_on_change(self):
        self._chat(1)
        self._set_paid(3)
        self._tick()
        # имитация set_paid: сброс TG-порогов связи
        self.c.execute("DELETE FROM tg_sent WHERE key LIKE 'paid:' || ? || ':%'", (self.tl,))
        self._set_paid(8)
        self.c.commit()
        self._set_paid(3)
        self._tick()
        self.assertEqual(len(self.fake.texts()), 2)

    def test_tutor_paid_null_silent(self):
        self._chat(1)
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    # ---------- сдачи ДЗ ----------
    def test_submission_sent_once_per_attempt(self):
        self._chat(1)
        hw = self._hw()
        self._sub(hw)
        self._tick()
        self.assertEqual(len(self.fake.texts()), 1)
        self.assertIn("Иван Ученик сдал работу", self.fake.texts()[0])
        self.assertIn("Вариант №7", self.fake.texts()[0])
        self.assertIn("проверьте", self.fake.texts()[0])
        self._tick()
        self.assertEqual(len(self.fake.texts()), 1)

    def test_resubmission_after_edit_sent(self):
        self._chat(1)
        hw = self._hw()
        sid = self._sub(hw, submitted_at=now_ms())
        self._tick()
        self.c.execute("UPDATE submissions SET submitted_at=?, edits=1 WHERE id=?",
                       (now_ms() + 1000, sid))
        self.c.commit()
        self._tick()
        self.assertEqual(len(self.fake.texts()), 2)
        self.assertIn("изменил ответ и сдал повторно", self.fake.texts()[1])

    def test_submission_before_link_not_sent(self):
        hw = self._hw()
        self._sub(hw, submitted_at=now_ms() - 60000)
        self._chat(1)  # привязка позже сдачи
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    def test_archived_and_foreign_courses_silent(self):
        self._chat(1)
        archived = self._course(archived=1)
        self._sub(self._hw(course=archived))
        other_tutor = self._user("tutor", "Чужой Репетитор")
        foreign = self._course(tutor=other_tutor)
        self._sub(self._hw(course=foreign))
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    def test_site_link_in_submission_text(self):
        config.SITE_URL = "https://kafedra.example.ru"
        self._chat(1)
        self._sub(self._hw())
        self._tick()
        self.assertIn("https://kafedra.example.ru", self.fake.texts()[0])

    # ---------- несколько чатов / режимы ----------
    def test_two_tutor_chats_independent(self):
        self._chat(1)
        self._chat(2)
        self._sub(self._hw())
        self._tick()
        self.assertEqual(len(self.fake.texts(1)), 1)
        self.assertEqual(len(self.fake.texts(2)), 1)

    def test_tutor_gets_no_deadline_events(self):
        self._chat(1)
        # дедлайн через 10 ч — ученику пришло бы due24, репетитору нет
        id_ = uid()
        due = (datetime.datetime.now() + datetime.timedelta(hours=10)).isoformat(timespec="minutes")
        self.c.execute("INSERT INTO homeworks(id,course_id,title,descr,due,student_id,created_at,kind,allow_edit)"
                       " VALUES(?,?,?,?,?,?,?,'text','until_grade')",
                       (id_, self.course, "Срочное ДЗ", "", due, None, now_ms()))
        self.c.commit()
        self._tick()
        self.assertEqual(self.fake.texts(), [])

    def test_403_removes_tutor_link(self):
        self._chat(1)
        self._set_paid(1)
        self.fake.fail_send = tg.TgError("Forbidden: bot was blocked by the user", 403)
        self._tick()
        self.assertIsNone(self.c.execute("SELECT 1 FROM tg_links WHERE chat_id=1").fetchone())


if __name__ == "__main__":
    unittest.main()