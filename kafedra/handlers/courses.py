"""Курсы: создание, подключение по коду, отключение ученика."""
import secrets

from ..helpers import (ApiError, course_or_404, delete_file_rows, enrolled,
                       notify, now_ms, to_int, uid)


def create_course(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if user["role"] != "tutor":
        raise ApiError("Создавать курсы могут только репетиторы", 403)
    title = str(b.get("title") or "").strip()
    if not title:
        raise ApiError("Укажите название курса")
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if not c.execute("SELECT 1 FROM courses WHERE code=?", (code,)).fetchone():
            break
    cid = uid()
    c.execute("INSERT INTO courses VALUES(?,?,?,?,?,?,?)",
              (cid, user["id"], title, str(b.get("subject") or "Другое"),
               str(b.get("desc") or ""), code, now_ms()))
    return {"ok": True, "courseId": cid, "code": code}


def join(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    if user["role"] != "student":
        raise ApiError("Подключаться к курсам могут только ученики", 403)
    code = str(b.get("code") or "").strip().upper()
    course = c.execute("SELECT * FROM courses WHERE code=?", (code,)).fetchone()
    if not course:
        raise ApiError("Курс с таким кодом не найден")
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


def set_paid(ctx):
    """Количество оплаченных занятий ученика в курсе (null — сброс)."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("courseId"), user, tutor_only=True)
    sid = b.get("studentId")
    en = c.execute("SELECT * FROM enrollments WHERE course_id=? AND student_id=?",
                   (course["id"], sid)).fetchone()
    if not en:
        raise ApiError("Ученик не подключён к курсу", 404)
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
    c.execute("UPDATE enrollments SET paid=?, paid_alerts=NULL WHERE id=?", (paid, en["id"]))
    return {"ok": True, "paid": paid}


def remove_student(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("courseId"), user, tutor_only=True)
    sid = b.get("studentId")
    c.execute("DELETE FROM enrollments WHERE course_id=? AND student_id=?", (course["id"], sid))
    c.execute("DELETE FROM lessons WHERE course_id=? AND student_id=?", (course["id"], sid))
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
