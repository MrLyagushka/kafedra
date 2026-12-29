"""Сборка полного состояния (/api/state) и демо-данные."""
import datetime
import json
import os

from . import config
from .auth import hash_pass
from .helpers import (file_meta, gen_invite_code, notify, now_ms, pub_user,
                      remaining_paid, run_lesson_hw, run_paid_alerts,
                      sub_versions, uid)
from .reminders import run_reminders, user_hours


def state(c, user):
    """Состояние, отфильтрованное по правам пользователя.

    Видны только свои курсы (репетитор) / подключённые (ученик), участники
    этих курсов (репетитор↔ученик), свои занятия/ДЗ/сдачи и уведомления.
    Форма ответа и имена полей сохранены — React-стор фильтрует клиентски.
    """
    run_reminders(c)
    run_lesson_hw(c)
    run_paid_alerts(c)
    me = user["id"]
    # архивные курсы скрыты везде (счётчик оплаченных их не касается — helpers)
    tutor_courses = {r["id"] for r in c.execute(
        "SELECT id FROM courses WHERE tutor_id=? AND archived=0", (me,))}
    joined = {r["course_id"] for r in c.execute(
        "SELECT e.course_id FROM enrollments e JOIN courses co ON co.id=e.course_id"
        " WHERE e.student_id=? AND co.archived=0", (me,))}
    my_courses = tutor_courses | joined
    all_courses = c.execute("SELECT * FROM courses").fetchall()
    courses = [{"id": r["id"], "tutorId": r["tutor_id"], "title": r["title"],
                "subject": r["subject"], "desc": r["descr"], "code": r["code"],
                "createdAt": r["created_at"]}
               for r in all_courses if r["id"] in my_courses]
    links = [{"id": r["id"], "tutorId": r["tutor_id"], "studentId": r["student_id"],
              "createdAt": r["created_at"],
              "paid": r["paid"], "remaining": remaining_paid(c, r)}
             for r in c.execute(
                 "SELECT * FROM teacher_links WHERE tutor_id=? OR student_id=?", (me, me))]
    # пользователи: сам + репетиторы моих курсов + ученики моих (репетиторских) курсов
    # + противоположные стороны моих связей репетитор↔ученик
    visible_users = ({me} | {r["tutor_id"] for r in all_courses if r["id"] in my_courses}
                     | {l["tutorId"] for l in links} | {l["studentId"] for l in links})
    enrollments = []
    for r in c.execute("SELECT * FROM enrollments"):
        if r["course_id"] not in my_courses:
            continue
        if r["course_id"] in tutor_courses:
            visible_users.add(r["student_id"])
        elif r["student_id"] != me:
            continue
        enrollments.append({"id": r["id"], "courseId": r["course_id"],
                            "studentId": r["student_id"], "joinedAt": r["joined_at"]})
    users = [pub_user(r) for r in c.execute("SELECT * FROM users")
             if r["id"] in visible_users]
    ls_map = {}
    for r in c.execute("SELECT lesson_id,student_id FROM lesson_students"):
        ls_map.setdefault(r["lesson_id"], []).append(r["student_id"])
    lesson_files = {}
    for r in c.execute("SELECT id,owner_id,name,size FROM files WHERE owner_type='lesson' ORDER BY uploaded_at"):
        lesson_files.setdefault(r["owner_id"], []).append(
            {"id": r["id"], "name": r["name"], "size": r["size"]})
    lessons = [{"id": r["id"], "courseId": r["course_id"], "studentId": r["student_id"],
                "studentIds": ls_map.get(r["id"], []),
                "date": r["date"], "time": r["time"], "duration": r["duration"],
                "topic": r["topic"], "reminded": bool(r["reminded"]),
                "seriesId": r["series_id"], "seriesIdx": r["series_idx"],
                "status": r["status"], "files": lesson_files.get(r["id"], [])}
               for r in c.execute("SELECT * FROM lessons")
               if r["course_id"] in tutor_courses
               or (r["course_id"] in my_courses and me in ls_map.get(r["id"], ()))]
    tutors = {r["id"]: r["tutor_id"] for r in all_courses}
    hw_students_map = {}
    for r in c.execute("SELECT hw_id,student_id FROM hw_students"):
        hw_students_map.setdefault(r["hw_id"], set()).add(r["student_id"])
    homeworks = []
    for r in c.execute("SELECT * FROM homeworks"):
        if r["course_id"] not in my_courses:
            continue
        # ученик видит: на весь курс (NULL), лично ему или через hw_students
        # (авто-выдача к уроку); 'none' не совпадает ни с чем — черновик скрыт
        if (r["course_id"] not in tutor_courses and r["student_id"] not in (None, me)
                and me not in hw_students_map.get(r["id"], ())):
            continue
        # правильные ответы видны репетитору и ученику только после сдачи работы
        may_see = tutors.get(r["course_id"]) == me or c.execute(
            "SELECT 1 FROM submissions WHERE hw_id=? AND student_id=?",
            (r["id"], me)).fetchone()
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
                          "studentIds": sorted(hw_students_map.get(r["id"], ())),
                          "lessonId": r["lesson_id"],
                          "createdAt": r["created_at"], "kind": r["kind"],
                          "allowEdit": r["allow_edit"], "questions": qs,
                          "files": file_meta(c, "hw", r["id"])})
    hw_course = {r["id"]: r["course_id"] for r in c.execute("SELECT id,course_id FROM homeworks")}
    submissions = [{"id": r["id"], "hwId": r["hw_id"], "studentId": r["student_id"],
                    "text": r["text"], "submittedAt": r["submitted_at"], "grade": r["grade"],
                    "comment": r["comment"], "gradedAt": r["graded_at"], "edits": r["edits"],
                    "files": file_meta(c, "submission", r["id"]),
                    "versions": sub_versions(c, r)}
                   for r in c.execute("SELECT * FROM submissions")
                   if r["student_id"] == me or hw_course.get(r["hw_id"]) in tutor_courses]
    notifications = [{"id": r["id"], "userId": r["user_id"], "text": r["text"],
                      "kind": r["kind"], "read": bool(r["read"]),
                      "createdAt": r["created_at"],
                      "link": json.loads(r["link"]) if r["link"] else None}
                     for r in c.execute(
                         "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100",
                         (user["id"],))]
    # версия раздаваемого index.html — для автоперезагрузки вкладок
    me_pub = pub_user(user)
    if user["role"] == "tutor":
        me_pub["tutorCode"] = user["tutor_code"]
        me_pub["hwPrompt"] = user["hw_prompt"]
    # личный код Telegram-бота (обе роли): старым пользователям генерируем лениво
    tg_code = user["tg_code"]
    if not tg_code:
        tg_code = gen_invite_code(c)
        c.execute("UPDATE users SET tg_code=? WHERE id=?", (tg_code, me))
    me_pub["tgCode"] = tg_code
    me_pub["remindHours"] = list(user_hours(user))
    bot = c.execute("SELECT value FROM tg_meta WHERE key='username'").fetchone()
    me_pub["tgBot"] = bot["value"] if bot else None
    me_pub["tgLinks"] = [
        {"id": r["id"], "name": r["name"], "mode": r["mode"],
         "createdAt": r["created_at"]}
        for r in c.execute(
            "SELECT * FROM tg_links WHERE student_id=? ORDER BY created_at", (me,))]
    return {"me": me_pub,
            "asset": int(os.path.getmtime(config.index_path()) * 1000),
            "db": {"users": users, "courses": courses, "enrollments": enrollments,
                   "lessons": lessons, "homeworks": homeworks,
                   "submissions": submissions, "notifications": notifications,
                   "links": links}}


def seed_demo(c):
    if c.execute("SELECT 1 FROM users WHERE email='demo@kafedra.ru'").fetchone():
        return
    tutor = uid()
    student = uid()
    t = now_ms()
    # OR IGNORE + rowcount: параллельный демо-вход уже сеет — не дублируем
    cur = c.execute("INSERT OR IGNORE INTO users(id,name,email,pass,role,created_at,tutor_code) VALUES(?,?,?,?,?,?,?)",
                    (tutor, "Анна Соколова", "demo@kafedra.ru", hash_pass("demo123"), "tutor", t, "DEMO24"))
    if cur.rowcount == 0:
        return
    c.execute("INSERT INTO users(id,name,email,pass,role,created_at,tutor_code) VALUES(?,?,?,?,?,?,?)",
              (student, "Иван Петров", "student@kafedra.ru", hash_pass("demo123"), "student", t, None))
    c.execute("INSERT INTO teacher_links(id,tutor_id,student_id,created_at) VALUES(?,?,?,?)",
              (uid(), tutor, student, t))
    course = uid()
    c.execute("INSERT INTO courses(id,tutor_id,title,subject,descr,code,created_at) VALUES(?,?,?,?,?,?,?)",
              (course, tutor, "Математика ЕГЭ · профиль", "Математика",
               "Подготовка к профильному ЕГЭ: разбор вариантов, тригонометрия, планиметрия, параметры.",
               "MATH24", t))
    c.execute("INSERT INTO enrollments(id,course_id,student_id,joined_at) VALUES(?,?,?,?)",
              (uid(), course, student, t - 6 * 86400000))
    day = lambda n: (datetime.date.today() + datetime.timedelta(days=n)).isoformat()
    for n, tm, topic in [(1, "17:00", "Тригонометрия: уравнения"),
                         (4, "17:00", "Планиметрия: окружности"),
                         (8, "16:00", "Пробный вариант №12"),
                         (-3, "17:00", "Стереометрия: сечения")]:
        lid = uid()
        c.execute("INSERT INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded) VALUES(?,?,?,?,?,?,?,0)",
                  (lid, course, student, day(n), tm, 90, topic))
        c.execute("INSERT OR IGNORE INTO lesson_students(lesson_id,student_id) VALUES(?,?)", (lid, student))
    hw1, hw2 = uid(), uid()
    c.execute("INSERT INTO homeworks(id,course_id,title,descr,due,student_id,created_at,kind,allow_edit)"
              " VALUES(?,?,?,?,?,?,?,'text','until_grade')",
              (hw1, course, "Вариант №7: задания 1–12",
               "Решите задания 1–12 из варианта №7. Оформите решение письменно, ответы пришлите текстом. Особое внимание — заданию 12 (тригонометрическое уравнение).",
               f"{day(2)}T20:00", None, t - 2 * 86400000))
    c.execute("INSERT INTO homeworks(id,course_id,title,descr,due,student_id,created_at,kind,allow_edit)"
              " VALUES(?,?,?,?,?,?,?,'text','until_grade')",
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
