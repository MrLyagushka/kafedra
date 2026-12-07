#!/usr/bin/env python3
"""Групповые занятия: lesson_students, studentIds в create/edit и файлы конспекта.

Переиспользует harness test_api.ApiTestCase (свой server.py на свободном порту,
временная БД). Покрывает: создание занятия/серии на несколько учеников,
совместимость с одиночным studentId, замену участников при edit, расписание
каждого участника, lessons_done (paid remaining) на каждого, файлы конспекта
(owner_type='lesson'): загрузка, скачивание участником и tutor, отказ
enrolled-не-участнику, лимит 5 файлов (edit добавляет, не заменяет).

Запуск: nix-shell -p python3 --run "python3 -m unittest discover -s tests -q"
"""
import datetime
import types

from test_api import ApiTestCase, _b64, _future_date, _next_weekday


def _past_date(days=1):
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


class TestLessonGroup(ApiTestCase):

    def _sc(self, n_students=2):
        """Репетитор + n учеников: связь по коду репетитора + курс с подключением."""
        tutor, _ = self.register("tutor")
        tutor_id = self.me(tutor)["id"]
        tcode = self.me(tutor)["tutorCode"]
        cid, ccode = self.mk_course(tutor)
        students, sids = [], []
        for i in range(n_students):
            tok, _ = self.register("student", name=f"Ученик {i}")
            self.ok("POST", "/api/join", {"code": tcode}, tok)
            self.join(tok, ccode)
            students.append(tok)
            sids.append(self.me(tok)["id"])
        return types.SimpleNamespace(tutor=tutor, tutor_id=tutor_id, course=cid, code=ccode,
                                     students=students, sids=sids,
                                     student=students[0], student_id=sids[0])

    def _mk_group(self, sc, sids=None, **extra):
        body = {"courseId": sc.course, "studentIds": sids if sids is not None else sc.sids,
                "date": _future_date(5), "time": "17:00", "topic": "Групповое"}
        body.update(extra)
        return self.ok("POST", "/api/lessons", body, sc.tutor)

    def _lesson(self, token, lid):
        return self.find(self.state(token)["db"]["lessons"], id=lid)

    @staticmethod
    def _file(name="конспект.txt", data=b"lesson notes"):
        return {"name": name, "mime": "text/plain", "data": _b64(data)}

    # ---------- создание / совместимость / валидация ----------
    def test_create_group_visible_to_each(self):
        sc = self._sc()
        lid = self._mk_group(sc)["id"]
        lt = self._lesson(sc.tutor, lid)
        self.assertEqual(sorted(lt["studentIds"]), sorted(sc.sids))
        self.assertEqual(lt["files"], [])
        for tok in sc.students:
            ls = self._lesson(tok, lid)
            self.assertIsNotNone(ls)
            self.assertEqual(sorted(ls["studentIds"]), sorted(sc.sids))
            self.assertTrue(self.has_notif(tok, kind="lesson", contains="Назначено занятие"))

    def test_compat_single_student_id(self):
        sc = self._sc()
        lid = self.mk_lesson(sc)["id"]  # старый payload: одиночный studentId
        self.assertEqual(self._lesson(sc.tutor, lid)["studentIds"], [sc.student_id])
        self.assertIsNotNone(self._lesson(sc.students[0], lid))
        self.assertIsNone(self._lesson(sc.students[1], lid))

    def test_create_requires_students(self):
        sc = self._sc()
        base = {"courseId": sc.course, "date": _future_date(), "time": "17:00", "topic": "Тема"}
        self.err("POST", "/api/lessons", 400, dict(base), sc.tutor)
        self.err("POST", "/api/lessons", 400, dict(base, studentIds=[]), sc.tutor)
        stranger, _ = self.register("student")
        data = self.err("POST", "/api/lessons", 400,
                        dict(base, studentIds=[self.me(stranger)["id"]]), sc.tutor)
        self.assertIn("не подключён", data["error"])

    def test_create_dedupes_ids(self):
        sc = self._sc()
        lid = self._mk_group(sc, sids=[sc.sids[0], sc.sids[0]])["id"]
        self.assertEqual(self._lesson(sc.tutor, lid)["studentIds"], [sc.sids[0]])

    def test_series_group(self):
        sc = self._sc()
        start = _next_weekday(0)
        res = self._mk_group(sc, date=start.isoformat(), topic="",
                             series={"weekdays": [{"weekday": 0, "time": "17:00"}],
                                     "count": 3, "topics": ["Алгебра", "Геометрия"]})
        self.assertEqual(res["count"], 3)
        for tok in [sc.tutor] + sc.students:
            ls = [l for l in self.state(tok)["db"]["lessons"] if l["courseId"] == sc.course]
            self.assertEqual(len(ls), 3)
            for l in ls:
                self.assertEqual(sorted(l["studentIds"]), sorted(sc.sids))

    # ---------- edit: замена участников ----------
    def test_edit_replaces_participants(self):
        sc = self._sc()
        lid = self._mk_group(sc, sids=[sc.sids[0]])["id"]
        self.ok("POST", "/api/lessons/edit",
                {"id": lid, "date": _future_date(6), "time": "18:00", "topic": "Групповое",
                 "studentIds": [sc.sids[1]]}, sc.tutor)
        self.assertEqual(self._lesson(sc.tutor, lid)["studentIds"], [sc.sids[1]])
        self.assertIsNone(self._lesson(sc.students[0], lid))
        self.assertIsNotNone(self._lesson(sc.students[1], lid))

    def test_edit_without_ids_keeps_participants(self):
        sc = self._sc()
        lid = self._mk_group(sc)["id"]
        self.ok("POST", "/api/lessons/edit",
                {"id": lid, "date": _future_date(6), "time": "18:00", "topic": "Групповое"}, sc.tutor)
        self.assertEqual(sorted(self._lesson(sc.tutor, lid)["studentIds"]), sorted(sc.sids))
        for tok in sc.students:
            self.assertIsNotNone(self._lesson(tok, lid))

    def test_edit_unenrolled_400(self):
        sc = self._sc()
        lid = self._mk_group(sc)["id"]
        stranger, _ = self.register("student")
        self.err("POST", "/api/lessons/edit", 400,
                 {"id": lid, "date": _future_date(6), "time": "18:00", "topic": "Групповое",
                  "studentIds": [self.me(stranger)["id"]]}, sc.tutor)
        self.assertEqual(sorted(self._lesson(sc.tutor, lid)["studentIds"]), sorted(sc.sids))

    # ---------- расписание и lessons_done на каждого ----------
    def test_lessons_done_per_student(self):
        sc = self._sc()
        for sid in sc.sids:
            self.ok("POST", "/api/students/paid", {"studentId": sid, "paid": 5}, sc.tutor)
        self._mk_group(sc, date=_past_date(1), time_="10:00")
        # репетитор видит обе связи; ученик — только свою
        db = self.state(sc.tutor)["db"]
        for sid in sc.sids:
            self.assertEqual(self.find(db["links"], tutorId=sc.tutor_id,
                                       studentId=sid)["remaining"], 4)
        for tok, sid in zip(sc.students, sc.sids):
            link = self.find(self.state(tok)["db"]["links"],
                             tutorId=sc.tutor_id, studentId=sid)
            self.assertEqual(link["remaining"], 4)
        # занятие только на первого — списывается только у него
        self._mk_group(sc, sids=[sc.sids[0]], date=_past_date(1), time_="11:00")
        db = self.state(sc.tutor)["db"]
        self.assertEqual(self.find(db["links"], studentId=sc.sids[0])["remaining"], 3)
        self.assertEqual(self.find(db["links"], studentId=sc.sids[1])["remaining"], 4)

    # ---------- файлы конспекта ----------
    def test_upload_download_access(self):
        sc = self._sc()
        outsider, _ = self.register("student")  # enrolled, но НЕ участник занятия
        self.join(outsider, sc.code)
        lid = self._mk_group(sc, sids=[sc.sids[0]], files=[self._file()])["id"]
        for tok in (sc.tutor, sc.students[0]):
            lt = self._lesson(tok, lid)
            self.assertEqual(len(lt["files"]), 1)
            f = lt["files"][0]
            self.assertEqual(f["name"], "конспект.txt")
            self.assertEqual(f["size"], len(b"lesson notes"))
            self.assertNotIn("data", f)
        fid = self._lesson(sc.tutor, lid)["files"][0]["id"]
        for tok in (sc.tutor, sc.students[0]):
            st, data, _ = self.req("GET", f"/api/files/{fid}", token=tok)
            self.assertEqual(st, 200)
            self.assertEqual(data, b"lesson notes")
        for tok in (sc.students[1], outsider):
            self.err("GET", f"/api/files/{fid}", 403, token=tok)
        self.err("GET", f"/api/files/{fid}", 401)

    def test_edit_adds_files(self):
        sc = self._sc()
        lid = self._mk_group(sc, files=[self._file("a.txt", b"aaa")])["id"]
        self.ok("POST", "/api/lessons/edit",
                {"id": lid, "date": _future_date(6), "time": "18:00", "topic": "Групповое",
                 "files": [self._file("b.txt", b"bbb")]}, sc.tutor)
        files = self._lesson(sc.tutor, lid)["files"]
        self.assertEqual([f["name"] for f in files], ["a.txt", "b.txt"])
        st, data, _ = self.req("GET", f"/api/files/{files[0]['id']}", token=sc.tutor)
        self.assertEqual((st, data), (200, b"aaa"))

    def test_file_limit_5(self):
        sc = self._sc()
        five = [self._file(f"f{i}.txt", b"x") for i in range(5)]
        lid = self._mk_group(sc, files=five)["id"]
        self.assertEqual(len(self._lesson(sc.tutor, lid)["files"]), 5)
        data = self.err("POST", "/api/lessons/edit", 400,
                        {"id": lid, "date": _future_date(6), "time": "18:00",
                         "topic": "Групповое", "files": [self._file("extra.txt")]}, sc.tutor)
        self.assertIn("Не больше 5", data["error"])
        self.err("POST", "/api/lessons", 400,
                 {"courseId": sc.course, "studentIds": sc.sids, "date": _future_date(),
                  "time": "17:00", "topic": "Тема",
                  "files": [self._file(f"g{i}.txt") for i in range(6)]}, sc.tutor)


if __name__ == "__main__":
    import unittest
    unittest.main()
