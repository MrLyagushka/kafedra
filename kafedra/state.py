"""Сборка полного состояния (/api/state) и демо-данные."""
import datetime
import json
import os

from . import config
from .auth import hash_pass
from .helpers import (file_meta, notify, now_ms, pub_user, run_reminders,
                      sub_versions, uid)


def state(c, user):
    run_reminders(c)
    users = [pub_user(r) for r in c.execute("SELECT * FROM users")]
    courses = [{"id": r["id"], "tutorId": r["tutor_id"], "title": r["title"],
                "subject": r["subject"], "desc": r["descr"], "code": r["code"],
                "createdAt": r["created_at"]}
               for r in c.execute("SELECT * FROM courses")]
    enrollments = [{"id": r["id"], "courseId": r["course_id"], "studentId": r["student_id"],
                    "joinedAt": r["joined_at"]}
                   for r in c.execute("SELECT * FROM enrollments")]
    lessons = [{"id": r["id"], "courseId": r["course_id"], "studentId": r["student_id"],
                "date": r["date"], "time": r["time"], "duration": r["duration"],
                "topic": r["topic"], "reminded": bool(r["reminded"]),
                "seriesId": r["series_id"], "seriesIdx": r["series_idx"]}
               for r in c.execute("SELECT * FROM lessons")]
    tutors = {r["id"]: r["tutor_id"] for r in c.execute("SELECT id,tutor_id FROM courses")}
    homeworks = []
    for r in c.execute("SELECT * FROM homeworks"):
        # правильные ответы видны репетитору и ученику только после сдачи работы
        may_see = tutors.get(r["course_id"]) == user["id"] or c.execute(
            "SELECT 1 FROM submissions WHERE hw_id=? AND student_id=?",
            (r["id"], user["id"])).fetchone()
        qs = []
        for q in c.execute("SELECT * FROM questions WHERE hw_id=? ORDER BY idx", (r["id"],)):
            qd = {"id": q["id"], "text": q["text"], "qtype": q["qtype"],
                  "options": json.loads(q["options"]),
                  "files": file_meta(c, "question", q["id"])}
            if may_see:
                qd["correct"] = q["correct"]
            qs.append(qd)
        homeworks.append({"id": r["id"], "courseId": r["course_id"], "title": r["title"],
                          "desc": r["descr"], "due": r["due"], "studentId": r["student_id"],
                          "createdAt": r["created_at"], "kind": r["kind"],
                          "allowEdit": r["allow_edit"], "questions": qs,
                          "files": file_meta(c, "hw", r["id"])})
    submissions = [{"id": r["id"], "hwId": r["hw_id"], "studentId": r["student_id"],
                    "text": r["text"], "submittedAt": r["submitted_at"], "grade": r["grade"],
                    "comment": r["comment"], "gradedAt": r["graded_at"], "edits": r["edits"],
                    "files": file_meta(c, "submission", r["id"]),
                    "versions": sub_versions(c, r)}
                   for r in c.execute("SELECT * FROM submissions")]
    notifications = [{"id": r["id"], "userId": r["user_id"], "text": r["text"],
                      "kind": r["kind"], "read": bool(r["read"]),
                      "createdAt": r["created_at"],
                      "link": json.loads(r["link"]) if r["link"] else None}
                     for r in c.execute(
                         "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100",
                         (user["id"],))]
    # версия раздаваемого index.html — для автоперезагрузки вкладок
    return {"me": pub_user(user),
            "asset": int(os.path.getmtime(config.index_path()) * 1000),
            "db": {"users": users, "courses": courses, "enrollments": enrollments,
                   "lessons": lessons, "homeworks": homeworks,
                   "submissions": submissions, "notifications": notifications}}


def seed_demo(c):
    if c.execute("SELECT 1 FROM users WHERE email='demo@kafedra.ru'").fetchone():
        return
    tutor = uid()
    student = uid()
    t = now_ms()
    c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
              (tutor, "Анна Соколова", "demo@kafedra.ru", hash_pass("demo123"), "tutor", t))
    c.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
              (student, "Иван Петров", "student@kafedra.ru", hash_pass("demo123"), "student", t))
    course = uid()
    c.execute("INSERT INTO courses VALUES(?,?,?,?,?,?,?)",
              (course, tutor, "Математика ЕГЭ · профиль", "Математика",
               "Подготовка к профильному ЕГЭ: разбор вариантов, тригонометрия, планиметрия, параметры.",
               "MATH24", t))
    c.execute("INSERT INTO enrollments VALUES(?,?,?,?)", (uid(), course, student, t - 6 * 86400000))
    day = lambda n: (datetime.date.today() + datetime.timedelta(days=n)).isoformat()
    for n, tm, topic in [(1, "17:00", "Тригонометрия: уравнения"),
                         (4, "17:00", "Планиметрия: окружности"),
                         (8, "16:00", "Пробный вариант №12"),
                         (-3, "17:00", "Стереометрия: сечения")]:
        c.execute("INSERT INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded) VALUES(?,?,?,?,?,?,?,0)",
                  (uid(), course, student, day(n), tm, 90, topic))
    hw1, hw2 = uid(), uid()
    c.execute("INSERT INTO homeworks VALUES(?,?,?,?,?,?,?,'text','until_grade')",
              (hw1, course, "Вариант №7: задания 1–12",
               "Решите задания 1–12 из варианта №7. Оформите решение письменно, ответы пришлите текстом. Особое внимание — заданию 12 (тригонометрическое уравнение).",
               f"{day(2)}T20:00", None, t - 2 * 86400000))
    c.execute("INSERT INTO homeworks VALUES(?,?,?,?,?,?,?,'text','until_grade')",
              (hw2, course, "Тригонометрия: 10 уравнений",
               "Решите 10 уравнений из подборки (файл в чате). Для каждого укажите корни, принадлежащие отрезку [−π; π/2].",
               f"{day(5)}T20:00", None, t - 86400000))
    c.execute("INSERT INTO submissions VALUES(?,?,?,?,?,NULL,'',NULL,0)",
              (uid(), hw1, student,
               "1) 0,5  2) 12  3) −4  4) 2,4  5) 90  6) 15  7) 3  8) 0,8  9) 25  10) 6  11) 72  12) x = π/6 + 2πk; x = 5π/6 + 2πk, k ∈ Z. На отрезке [−π; π/2]: −7π/6 не входит; подходит π/6.",
               t - 3600000))
    notify(c, tutor, "Иван Петров сдал работу «Вариант №7: задания 1–12» — проверьте.",
           "submission", {"courseId": course, "tab": "hw"})
    notify(c, student, "Новое ДЗ по курсу «Математика ЕГЭ · профиль»: «Тригонометрия: 10 уравнений».",
           "hw", {"courseId": course, "tab": "hw"})
