"""Домашние задания: создание, переназначение, привязка к уроку, удаление."""
import json

from ..helpers import (ApiError, course_or_404, delete_file_rows, enrolled,
                       notify, notify_hw, now_ms, save_files, uid,
                       valid_date, valid_time)


def create_homework(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("courseId"), user, tutor_only=True)
    title, desc, due = str(b.get("title") or "").strip(), str(b.get("desc") or "").strip(), str(b.get("due") or "")
    kind = b.get("kind") if b.get("kind") in ("text", "test") else "text"
    questions = []
    for item in b.get("questions") or []:
        if isinstance(item, str):
            item = {"text": item}
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        qtype = item.get("qtype") if item.get("qtype") in ("input", "choice") else "input"
        options = [str(o).strip()[:300] for o in (item.get("options") or []) if str(o).strip()]
        correct = str(item.get("correct") or "").strip()[:500]
        if qtype == "choice":
            if len(options) < 2:
                raise ApiError(f"У вопроса «{text[:40]}» нужно минимум 2 варианта")
            if correct not in options:
                raise ApiError(f"Отметьте правильный вариант у вопроса «{text[:40]}»")
        questions.append({"text": text[:500], "qtype": qtype, "options": options,
                          "correct": correct, "files": item.get("files") or []})
    if not title or not due or (kind == "text" and not desc):
        raise ApiError("Заполните название, задание и дедлайн")
    due_date, _, due_time = due.partition("T")
    if not valid_date(due_date) or (due_time and not valid_time(due_time)):
        raise ApiError("Некорректный дедлайн — укажите дату YYYY-MM-DD и время HH:MM")
    if kind == "test" and not questions:
        raise ApiError("Добавьте хотя бы один вопрос")
    if len(questions) > 30:
        raise ApiError("Не больше 30 вопросов")
    sid = b.get("studentId") or None
    # 'none' — черновик «никому»: без проверки enrolled и без уведомлений
    if sid and sid != "none" and not enrolled(c, course["id"], sid):
        raise ApiError("Ученик не подключён к курсу")
    hid = uid()
    allow_edit = b.get("allowEdit") if b.get("allowEdit") in ("until_grade", "never", "always") else "until_grade"
    c.execute("INSERT INTO homeworks(id,course_id,title,descr,due,student_id,created_at,kind,allow_edit)"
              " VALUES(?,?,?,?,?,?,?,?,?)",
              (hid, course["id"], title, desc, due, sid, now_ms(), kind, allow_edit))
    for i, q in enumerate(questions):
        qid = uid()
        c.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?)",
                  (qid, hid, i, q["text"], q["qtype"], q["correct"],
                   json.dumps(q["options"], ensure_ascii=False)))
        qfiles = q.get("files") or []
        if len(qfiles) > 3:
            raise ApiError("Не больше 3 файлов на вопрос")
        save_files(c, "question", qid, user["id"], qfiles)
    save_files(c, "hw", hid, user["id"], b.get("files"))
    targets = [] if sid == "none" else ([sid] if sid else [r["student_id"] for r in c.execute(
        "SELECT student_id FROM enrollments WHERE course_id=?", (course["id"],))])
    hw = {"id": hid, "title": title, "due": due, "kind": kind}
    for t in targets:
        notify_hw(c, course, hw, t)
    return {"ok": True, "id": hid}


def _hw_or_404(c, b, user):
    hw = c.execute("SELECT * FROM homeworks WHERE id=?", (b.get("hwId"),)).fetchone()
    if not hw:
        raise ApiError("ДЗ не найдено", 404)
    course = course_or_404(c, hw["course_id"], user, tutor_only=True)
    return hw, course


def reassign_homework(ctx):
    """Переназначение созданного ДЗ ученику курса (сброс привязки к уроку)."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    hw, course = _hw_or_404(c, b, user)
    sid = b.get("studentId")
    if not sid or not enrolled(c, course["id"], sid):
        raise ApiError("Ученик не подключён к курсу")
    c.execute("UPDATE homeworks SET student_id=?, lesson_id=NULL, lesson_issued=0 WHERE id=?",
              (sid, hw["id"]))
    c.execute("DELETE FROM hw_students WHERE hw_id=?", (hw["id"],))
    notify_hw(c, course, hw, sid)
    return {"ok": True}


def link_homework_lesson(ctx):
    """Привязка ДЗ к уроку того же курса (null/'' — отвязать).

    Авто-выдача участникам урока при его начале — helpers.run_lesson_hw.
    """
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    hw, course = _hw_or_404(c, b, user)
    lid = b.get("lessonId") or None
    if lid:
        l = c.execute("SELECT course_id FROM lessons WHERE id=?", (lid,)).fetchone()
        if not l or l["course_id"] != hw["course_id"]:
            raise ApiError("Занятие не найдено в курсе этого ДЗ")
    c.execute("UPDATE homeworks SET lesson_id=?, lesson_issued=0 WHERE id=?", (lid, hw["id"]))
    return {"ok": True}


def delete_homework(ctx):
    """Полное удаление ДЗ владельцем курса: вопросы, ответы, файлы, связки.

    Урок и paid-счётчики не затрагиваются; получатели выдачи узнают об удалении.
    """
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    hw, course = _hw_or_404(c, b, user)
    sids = [r["student_id"] for r in c.execute(
        "SELECT student_id FROM hw_students WHERE hw_id=?", (hw["id"],))]
    if not sids and hw["student_id"] != "none":
        sids = [hw["student_id"]] if hw["student_id"] else [r["student_id"] for r in c.execute(
            "SELECT student_id FROM enrollments WHERE course_id=?", (course["id"],))]
    fids = [r["id"] for r in c.execute(
        "SELECT id FROM files WHERE (owner_type='hw' AND owner_id=?)"
        " OR (owner_type='question' AND owner_id IN (SELECT id FROM questions WHERE hw_id=?))"
        " OR (owner_type='submission' AND owner_id IN (SELECT id FROM submissions WHERE hw_id=?))",
        (hw["id"], hw["id"], hw["id"]))]
    delete_file_rows(c, fids)
    c.execute("DELETE FROM submission_versions WHERE sub_id IN (SELECT id FROM submissions WHERE hw_id=?)",
              (hw["id"],))
    c.execute("DELETE FROM submissions WHERE hw_id=?", (hw["id"],))
    c.execute("DELETE FROM questions WHERE hw_id=?", (hw["id"],))
    c.execute("DELETE FROM hw_students WHERE hw_id=?", (hw["id"],))
    c.execute("DELETE FROM notifications WHERE link LIKE ?", ('%"hwId": "' + hw["id"] + '"%',))
    c.execute("DELETE FROM homeworks WHERE id=?", (hw["id"],))
    for sid in sids:
        notify(c, sid,
               f"ДЗ «{hw['title']}» по курсу «{course['title']}» удалено репетитором.",
               "hw", {"courseId": course["id"], "tab": "hw"})
    return {"ok": True}


def update_homework_desc(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    hw = c.execute("SELECT * FROM homeworks WHERE id=?", (b.get("hwId"),)).fetchone()
    if not hw:
        raise ApiError("ДЗ не найдено", 404)
    course_or_404(c, hw["course_id"], user, tutor_only=True)
    desc = str(b.get("desc") or "").strip()
    if len(desc) > 2000:
        raise ApiError("Описание длиннее 2000 символов")
    c.execute("UPDATE homeworks SET descr=? WHERE id=?", (desc, hw["id"]))
    return {"ok": True}
