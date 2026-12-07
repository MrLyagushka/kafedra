"""Домашние задания: создание (текст/тест, вопросы, файлы)."""
import json

from ..helpers import (ApiError, course_or_404, enrolled, file_meta, notify,
                       now_ms, save_files, uid, valid_date, valid_time)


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
    if sid and not enrolled(c, course["id"], sid):
        raise ApiError("Ученик не подключён к курсу")
    hid = uid()
    allow_edit = b.get("allowEdit") if b.get("allowEdit") in ("until_grade", "never", "always") else "until_grade"
    c.execute("INSERT INTO homeworks VALUES(?,?,?,?,?,?,?,?,?)",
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
    nfiles = c.execute("SELECT COUNT(*) FROM files WHERE owner_type='hw' AND owner_id=?",
                       (hid,)).fetchone()[0]
    targets = [sid] if sid else [r["student_id"] for r in c.execute(
        "SELECT student_id FROM enrollments WHERE course_id=?", (course["id"],))]
    label = "Тест" if kind == "test" else "Новое ДЗ"
    for t in targets:
        notify(c, t, f"{label} по курсу «{course['title']}»: «{title}». Дедлайн {due.replace('T', ' ')}."
               + (f" Файлов: {nfiles}." if nfiles else ""),
               "hw", {"courseId": course["id"], "tab": "hw", "hwId": hid})
    return {"ok": True, "id": hid}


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
