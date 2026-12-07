"""Скачивание файлов (GET /api/files/<id>, авторизация Bearer или ?token=)."""
import os
from urllib.parse import quote

from .. import config
from ..helpers import ApiError, RawResponse, course_or_404, enrolled


def download(ctx):
    c = ctx.c
    user = ctx.auth((ctx.query.get("token") or [None])[0])
    f = c.execute("SELECT * FROM files WHERE id=?", (ctx.params["id"],)).fetchone()
    if not f:
        raise ApiError("Файл не найден", 404)
    if f["owner_type"] == "hw":
        hw = c.execute("SELECT * FROM homeworks WHERE id=?", (f["owner_id"],)).fetchone()
        course = course_or_404(c, hw["course_id"]) if hw else None
        allowed = course and (course["tutor_id"] == user["id"] or enrolled(c, course["id"], user["id"]))
    elif f["owner_type"] == "lesson":
        l = c.execute("SELECT * FROM lessons WHERE id=?", (f["owner_id"],)).fetchone()
        course = course_or_404(c, l["course_id"]) if l else None
        # конспект видят tutor курса и участники занятия (не все enrolled)
        allowed = course and (course["tutor_id"] == user["id"] or c.execute(
            "SELECT 1 FROM lesson_students WHERE lesson_id=? AND student_id=?",
            (l["id"], user["id"])).fetchone())
    elif f["owner_type"] == "question":
        q = c.execute("SELECT * FROM questions WHERE id=?", (f["owner_id"],)).fetchone()
        hw = c.execute("SELECT * FROM homeworks WHERE id=?", (q["hw_id"],)).fetchone() if q else None
        course = course_or_404(c, hw["course_id"]) if hw else None
        allowed = course and (course["tutor_id"] == user["id"] or enrolled(c, course["id"], user["id"]))
    else:
        sub = c.execute("SELECT * FROM submissions WHERE id=?", (f["owner_id"],)).fetchone()
        hw = c.execute("SELECT * FROM homeworks WHERE id=?", (sub["hw_id"],)).fetchone() if sub else None
        course = course_or_404(c, hw["course_id"]) if hw else None
        allowed = sub and (sub["student_id"] == user["id"] or (course and course["tutor_id"] == user["id"]))
    if not allowed:
        raise ApiError("Нет доступа к файлу", 403)
    hdrs = {"Content-Disposition": "attachment; filename*=UTF-8''" + quote(f["name"])}
    if f["storage"] == "disk":
        path = os.path.join(config.uploads_dir(), f["id"])
        if not os.path.isfile(path):
            raise ApiError("Файл не найден", 404)
        return RawResponse(None, f["mime"], hdrs, path=path)  # стриминг с диска
    return RawResponse(f["data"], f["mime"], hdrs)
