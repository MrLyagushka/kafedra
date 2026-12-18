"""Курсы: создание, подключение по коду, привязка учеников, отключение ученика."""
from ..helpers import (ApiError, course_or_404, delete_file_rows, enrolled,
                       gen_invite_code, linked, notify, now_ms, to_int, uid)


def create_course(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if user["role"] != "tutor":
        raise ApiError("Создавать курсы могут только репетиторы", 403)
    title = str(b.get("title") or "").strip()
    if not title:
        raise ApiError("Укажите название курса")
    code = gen_invite_code(c)
    cid = uid()
    c.execute("INSERT INTO courses(id,tutor_id,title,subject,descr,code,created_at) VALUES(?,?,?,?,?,?,?)",
              (cid, user["id"], title, str(b.get("subject") or "Другое"),
               str(b.get("desc") or ""), code, now_ms()))
    return {"ok": True, "courseId": cid, "code": code}


def edit_course(ctx):
    """Редактирование курса: только tutor-владелец, валидация как при create."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("id"), user, tutor_only=True)
    title = str(b.get("title") or "").strip()
    if not title:
        raise ApiError("Укажите название курса")
    c.execute("UPDATE courses SET title=?, subject=?, descr=? WHERE id=?",
              (title, str(b.get("subject") or "Другое"), str(b.get("descr") or ""), course["id"]))
    return {"ok": True}


def delete_course(ctx):
    """«Удаление» курса = архив: данные целы, курс скрыт везде (course_or_404)."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("id"), user, tutor_only=True)
    c.execute("UPDATE courses SET archived=1 WHERE id=?", (course["id"],))
    return {"ok": True}


def join(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if user["role"] != "student":
        raise ApiError("Подключаться к курсам могут только ученики", 403)
    code = str(b.get("code") or "").strip().upper()
    # код может быть кодом репетитора (привязка) или кодом курса (подключение)
    tutor = c.execute("SELECT * FROM users WHERE tutor_code=? AND role='tutor'",
                      (code,)).fetchone()
    if tutor:
        if linked(c, tutor["id"], user["id"]):
            raise ApiError("Вы уже привязаны к этому репетитору")
        c.execute("INSERT INTO teacher_links(id,tutor_id,student_id,created_at) VALUES(?,?,?,?)",
                  (uid(), tutor["id"], user["id"], now_ms()))
        notify(c, tutor["id"], f"{user['name']} привязался к вам как ученик.", "student")
        notify(c, user["id"],
               f"Вы привязаны к репетитору {tutor['name']}. Он сможет назначать вам курсы.",
               "info")
        return {"ok": True, "tutorId": tutor["id"]}
    course = c.execute("SELECT * FROM courses WHERE code=? AND archived=0", (code,)).fetchone()
    if not course:
        raise ApiError("Код не найден")
    if enrolled(c, course["id"], user["id"]):
        raise ApiError("Вы уже подключены к этому курсу")
    c.execute("INSERT INTO enrollments(id,course_id,student_id,joined_at) VALUES(?,?,?,?)",
              (uid(), course["id"], user["id"], now_ms()))
    notify(c, course["tutor_id"], f"{user['name']} подключился к курсу «{course['title']}».",
           "student", {"courseId": course["id"], "tab": "students"})
    tutor = c.execute("SELECT * FROM users WHERE id=?", (course["tutor_id"],)).fetchone()
    notify(c, user["id"],
           f"Вы подключены к курсу «{course['title']}». Репетитор: {tutor['name'] if tutor else ''}.",
           "info", {"courseId": course["id"], "tab": "schedule"})
    return {"ok": True, "courseId": course["id"]}


def assign_student(ctx):
    """Репетитор назначает курс привязанному ученику."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("courseId"), user, tutor_only=True)
    sid = b.get("studentId")
    if not linked(c, user["id"], sid):
        raise ApiError("Ученик не привязан к вам — отправьте ему свой код репетитора", 400)
    if enrolled(c, course["id"], sid):
        raise ApiError("Ученик уже подключён к этому курсу")
    c.execute("INSERT INTO enrollments(id,course_id,student_id,joined_at) VALUES(?,?,?,?)",
              (uid(), course["id"], sid, now_ms()))
    notify(c, sid, f"Репетитор {user['name']} назначил вам курс «{course['title']}».",
           "info", {"courseId": course["id"], "tab": "schedule"})
    return {"ok": True, "courseId": course["id"]}


def unlink_student(ctx):
    """Отвязка ученика: только связь; enrollments и занятия сохраняются."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if user["role"] != "tutor":
        raise ApiError("Отвязывать учеников могут только репетиторы", 403)
    link = linked(c, user["id"], b.get("studentId"))
    if not link:
        raise ApiError("Ученик не привязан к вам", 404)
    c.execute("DELETE FROM teacher_links WHERE id=?", (link["id"],))
    notify(c, link["student_id"],
           f"Репетитор {user['name']} отвязал вас от себя. Курсы и занятия сохранены.")
    return {"ok": True}


def set_paid(ctx):
    """Количество оплаченных занятий ученика у репетитора (null — сброс).

    Счётчик на связи репетитор↔ученик: занятия считаются во всех курсах
    репетитора. Принимает абсолютное значение {studentId, paid}.
    """
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if user["role"] != "tutor":
        raise ApiError("Устанавливать оплату могут только репетиторы", 403)
    link = linked(c, user["id"], b.get("studentId"))
    if not link:
        raise ApiError("Ученик не привязан к вам", 404)
    raw = b.get("paid")
    if raw is None:
        paid = None
    else:
        if isinstance(raw, bool) or (isinstance(raw, float) and not raw.is_integer()):
            raise ApiError("Некорректное число оплаченных занятий")
        paid = to_int(raw, "Некорректное число оплаченных занятий")
        if paid < 0:
            raise ApiError("Число оплаченных занятий не может быть отрицательным")
    # сброс высланных порогов — при пополнении уведомления придут снова
    c.execute("UPDATE teacher_links SET paid=?, paid_alerts=NULL WHERE id=?", (paid, link["id"]))
    c.execute("DELETE FROM tg_sent WHERE key LIKE 'paid:' || ? || ':%'", (link["id"],))
    return {"ok": True, "paid": paid}


def remove_student(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("courseId"), user, tutor_only=True)
    sid = b.get("studentId")
    c.execute("DELETE FROM enrollments WHERE course_id=? AND student_id=?", (course["id"], sid))
    # групповые занятия: убираем ученика из участников; осиротевшие занятия
    # (без участников) удаляем вместе с файлами конспектов
    c.execute("DELETE FROM lesson_students WHERE student_id=? AND lesson_id IN (SELECT id FROM lessons WHERE course_id=?)",
              (sid, course["id"]))
    orphan = [r["id"] for r in c.execute(
        "SELECT id FROM lessons WHERE course_id=? AND id NOT IN (SELECT lesson_id FROM lesson_students)",
        (course["id"],))]
    if orphan:
        ph = ",".join("?" * len(orphan))
        fids = [r["id"] for r in c.execute(
            f"SELECT id FROM files WHERE owner_type='lesson' AND owner_id IN ({ph})", orphan)]
        delete_file_rows(c, fids)
        c.execute(f"DELETE FROM lessons WHERE id IN ({ph})", orphan)
    # осиротевшие файлы сдач удаляем вместе со строками (и с диска)
    sub_ids = [r["id"] for r in c.execute(
        "SELECT id FROM submissions WHERE student_id=? AND hw_id IN (SELECT id FROM homeworks WHERE course_id=?)",
        (sid, course["id"]))]
    if sub_ids:
        ph = ",".join("?" * len(sub_ids))
        fids = [r["id"] for r in c.execute(
            f"SELECT id FROM files WHERE owner_type='submission' AND owner_id IN ({ph})", sub_ids)]
        delete_file_rows(c, fids)
    c.execute("DELETE FROM submission_versions WHERE sub_id IN (SELECT id FROM submissions WHERE student_id=? AND hw_id IN (SELECT id FROM homeworks WHERE course_id=?))", (sid, course["id"]))
    c.execute("DELETE FROM submissions WHERE student_id=? AND hw_id IN (SELECT id FROM homeworks WHERE course_id=?)", (sid, course["id"]))
    notify(c, sid, f"Вы отключены от курса «{course['title']}».", "info")
    return {"ok": True}
