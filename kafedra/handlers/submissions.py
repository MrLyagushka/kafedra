"""Сдачи работ и оценивание (оценка привязана к версии с MAX(idx))."""
import json

from ..helpers import (ApiError, course_or_404, delete_file_rows, enrolled,
                       ensure_baseline_version, file_meta, notify, now_ms,
                       save_files, to_int, uid)


def submit(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    hw = c.execute("SELECT * FROM homeworks WHERE id=?", (b.get("hwId"),)).fetchone()
    if not hw:
        raise ApiError("Задание не найдено", 404)
    course = course_or_404(c, hw["course_id"])
    if not enrolled(c, course["id"], user["id"]):
        raise ApiError("Вы не подключены к курсу", 403)
    # лично выданное — только адресату; 'none' — участникам hw_students
    # (авто-выдача к уроку); черновик 'none' без набора закрыт для всех
    if (hw["student_id"] and hw["student_id"] != user["id"]
            and not c.execute("SELECT 1 FROM hw_students WHERE hw_id=? AND student_id=?",
                              (hw["id"], user["id"])).fetchone()):
        raise ApiError("Это задание выдано другому ученику", 403)
    text = str(b.get("text") or "").strip()
    if hw["kind"] == "test":
        try:
            answers = json.loads(text)
            assert isinstance(answers, dict)
        except Exception:
            raise ApiError("Некорректные ответы теста")
        qs = c.execute("SELECT id FROM questions WHERE hw_id=? ORDER BY idx", (hw["id"],)).fetchall()
        clean = {}
        for q in qs:
            val = str(answers.get(q["id"]) or "").strip()
            if not val:
                raise ApiError("Ответьте на все вопросы теста")
            clean[q["id"]] = val[:2000]
        text = json.dumps(clean, ensure_ascii=False)
    elif not text:
        raise ApiError("Напишите ответ")
    sub = c.execute("SELECT * FROM submissions WHERE hw_id=? AND student_id=?",
                    (hw["id"], user["id"])).fetchone()
    if sub:
        ensure_baseline_version(c, sub)
    regrade = False
    if sub:
        if hw["allow_edit"] == "never":
            raise ApiError("Репетитор запретил изменять ответ по этому заданию")
        if sub["grade"] is not None:
            if hw["allow_edit"] != "always":
                raise ApiError("Работа уже оценена — изменить нельзя")
            regrade = True
        if regrade:
            c.execute("UPDATE submissions SET text=?, submitted_at=?, edits=edits+1, grade=NULL, comment='', graded_at=NULL WHERE id=?",
                      (text, now_ms(), sub["id"]))
        else:
            c.execute("UPDATE submissions SET text=?, submitted_at=?, edits=edits+1 WHERE id=?",
                      (text, now_ms(), sub["id"]))
        sub_id = sub["id"]
    else:
        sub_id = uid()
        c.execute("INSERT INTO submissions VALUES(?,?,?,?,?,NULL,'',NULL,0)",
                  (sub_id, hw["id"], user["id"], text, now_ms()))
    for fid in b.get("removeFileIds") or []:
        own = c.execute("SELECT id FROM files WHERE id=? AND owner_type='submission' AND owner_id=? AND uploader_id=?",
                        (fid, sub_id, user["id"])).fetchone()
        if own:
            delete_file_rows(c, [own["id"]])  # строка + копия на диске
    save_files(c, "submission", sub_id, user["id"], b.get("addFiles"))
    names = [f["name"] for f in file_meta(c, "submission", sub_id)]
    vidx = (c.execute("SELECT COALESCE(MAX(idx),0) FROM submission_versions WHERE sub_id=?",
                      (sub_id,)).fetchone()[0]) + 1
    c.execute("INSERT INTO submission_versions VALUES(?,?,?,?,?,?,?,?)",
              (uid(), sub_id, vidx, text, now_ms(), None, "", json.dumps(names, ensure_ascii=False)))
    nfiles = c.execute("SELECT COUNT(*) FROM files WHERE owner_type='submission' AND owner_id=?",
                       (sub_id,)).fetchone()[0]
    files_note = f" Файлов: {nfiles}." if nfiles else ""
    if sub and regrade:
        notify(c, course["tutor_id"], f"{user['name']} изменил ответ по «{hw['title']}» после оценки — оценка сброшена, проверьте повторно." + files_note, "submission", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
    elif sub:
        notify(c, course["tutor_id"], f"{user['name']} изменил работу «{hw['title']}» — проверьте обновлённый ответ." + files_note, "submission", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
    else:
        notify(c, course["tutor_id"], f"{user['name']} сдал работу «{hw['title']}» — проверьте." + files_note, "submission", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
    return {"ok": True}


def grade(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    sub = c.execute("SELECT * FROM submissions WHERE id=?", (b.get("subId"),)).fetchone()
    if not sub:
        raise ApiError("Ответ не найден", 404)
    hw = c.execute("SELECT * FROM homeworks WHERE id=?", (sub["hw_id"],)).fetchone()
    course = course_or_404(c, hw["course_id"], user, tutor_only=True)
    grade = to_int(b.get("grade"), "Оценка от 2 до 5")
    if grade not in (2, 3, 4, 5):
        raise ApiError("Оценка от 2 до 5")
    comment = str(b.get("comment") or "").strip()
    c.execute("UPDATE submissions SET grade=?, comment=?, graded_at=? WHERE id=?",
              (grade, comment, now_ms(), sub["id"]))
    c.execute("UPDATE submission_versions SET grade=?, comment=? WHERE sub_id=? AND idx=(SELECT MAX(idx) FROM submission_versions WHERE sub_id=?)",
              (grade, comment, sub["id"], sub["id"]))
    notify(c, sub["student_id"],
           f"Работа «{hw['title']}» проверена: оценка {grade}/5." + (f" Комментарий: «{comment}»" if comment else ""),
           "grade", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})
    return {"ok": True}
