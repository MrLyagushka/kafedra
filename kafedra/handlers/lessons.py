"""Занятия: создание (в т.ч. серии), перенос, удаление."""
import datetime

from ..helpers import (ApiError, course_or_404, delete_file_rows, enrolled,
                       fmt_dt, notify, now_ms, save_files, to_int, uid, valid_date,
                       valid_time)


def _student_ids(c, cid, b, required=True):
    """studentIds: [id,...] (минимум 1, все enrolled); совместимость: studentId.

    required=False (edit): без обоих полей → None — участники не меняются.
    """
    raw = b.get("studentIds")
    if raw is None:
        if b.get("studentId"):
            raw = [b["studentId"]]
        elif required:
            raw = []
        else:
            return None
    if not isinstance(raw, list) or not raw:
        raise ApiError("Выберите хотя бы одного ученика")
    sids = []
    for sid in raw:
        if not isinstance(sid, str) or not sid:
            raise ApiError("Некорректный ученик")
        if sid not in sids:
            sids.append(sid)
    for sid in sids:
        if not enrolled(c, cid, sid):
            raise ApiError("Ученик не подключён к курсу")
    return sids


def _set_participants(c, lid, sids):
    c.execute("DELETE FROM lesson_students WHERE lesson_id=?", (lid,))
    for sid in sids:
        c.execute("INSERT OR IGNORE INTO lesson_students(lesson_id,student_id) VALUES(?,?)", (lid, sid))


def _participants(c, lid):
    return [r["student_id"] for r in c.execute(
        "SELECT student_id FROM lesson_students WHERE lesson_id=?", (lid,))]


def create_lessons(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    course = course_or_404(c, b.get("courseId"), user, tutor_only=True)
    sids = _student_ids(c, course["id"], b)
    date, tm, topic = str(b.get("date") or ""), str(b.get("time") or ""), str(b.get("topic") or "").strip()
    if not valid_date(date) or not valid_time(tm):
        raise ApiError("Укажите дату и время занятия")
    d0 = datetime.date.fromisoformat(date)
    series = b.get("series") or {}
    raw_count = series.get("count")
    count = to_int(1 if raw_count is None else raw_count, "Некорректное число занятий")
    until = series.get("until") or None
    topics = [str(t).strip()[:100] for t in (series.get("topics") or []) if str(t).strip()]
    if not topic and not topics:
        raise ApiError("Укажите тему занятия или список тем серии")
    if not topic:
        topic = topics[0]
    slots = {}
    for it in (series.get("weekdays") or []):
        wd, wtm = it.get("weekday"), str(it.get("time") or "")
        if not isinstance(wd, int) or not 0 <= wd <= 6 or not valid_time(wtm):
            raise ApiError("Некорректный день недели или время")
        slots[wd] = wtm
    if series and not slots:
        raise ApiError("Выберите хотя бы один день недели")
    if not 1 <= count <= 60:
        raise ApiError("Число занятий в серии — от 1 до 60")
    if until and not valid_date(until):
        raise ApiError("Некорректная дата окончания серии")
    duration = to_int(b.get("duration") or 60, "Некорректная длительность")
    made = []
    series_id = uid() if slots else None
    d = d0
    for _ in range(732):
        if len(made) >= (count if slots else 1):
            break
        if until and d.isoformat() > until:
            break
        if not slots or d.weekday() in slots:
            t = slots[d.weekday()] if slots else tm
            tp = topics[len(made) % len(topics)] if topics else topic
            lid = uid()
            # lessons.student_id — dormant (NOT NULL): первый ученик группы
            c.execute("INSERT INTO lessons(id,course_id,student_id,date,time,duration,topic,reminded,series_id,series_idx,scheduled_at) VALUES(?,?,?,?,?,?,?,0,?,?,?)",
                      (lid, course["id"], sids[0], d.isoformat(), t, duration, tp, series_id, len(made), now_ms()))
            _set_participants(c, lid, sids)
            save_files(c, "lesson", lid, user["id"], b.get("files"))
            made.append((lid, d.isoformat(), t, tp))
        d += datetime.timedelta(days=1)
    if not made:
        raise ApiError("Серия не содержит занятий — проверьте дни недели и дату окончания")
    link = {"courseId": course["id"], "tab": "schedule"}
    for sid in ([] if b.get("silent") is True else sids):
        if len(made) == 1:
            notify(c, sid, f"Назначено занятие по курсу «{course['title']}»: «{made[0][3]}» — {fmt_dt(made[0][1], made[0][2])}.", "lesson", link)
        else:
            notify(c, sid, f"Назначена серия из {len(made)} занятий по курсу «{course['title']}» с {fmt_dt(made[0][1], made[0][2])}.", "lesson", link)
    return {"ok": True, "id": made[0][0], "count": len(made)}


def edit_lesson(ctx):
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    l = c.execute("SELECT * FROM lessons WHERE id=?", (str(b.get("id") or ""),)).fetchone()
    if not l:
        raise ApiError("Занятие не найдено", 404)
    course = course_or_404(c, l["course_id"], user, tutor_only=True)
    sids = _student_ids(c, course["id"], b, required=False)
    date, tm = str(b.get("date") or ""), str(b.get("time") or "")
    topic = str(b.get("topic") or "").strip()
    if not valid_date(date) or not valid_time(tm) or not topic:
        raise ApiError("Укажите дату, время и тему занятия")
    dur = to_int(b.get("duration") or l["duration"], "Некорректная длительность")
    targets = [l]
    if b.get("scope") == "chain" and l["series_id"]:
        targets = c.execute("SELECT * FROM lessons WHERE series_id=? AND series_idx>=? ORDER BY series_idx",
                            (l["series_id"], l["series_idx"])).fetchall()
    delta = (datetime.datetime.fromisoformat(f"{date}T{tm}")
             - datetime.datetime.fromisoformat(f"{l['date']}T{l['time']}"))
    for r in targets:
        nd = datetime.datetime.fromisoformat(f"{r['date']}T{r['time']}") + delta
        c.execute("UPDATE lessons SET date=?, time=?, duration=?, topic=? WHERE id=?",
                  (nd.date().isoformat(), nd.strftime("%H:%M"), dur, topic, r["id"]))
        if delta:  # перенос по времени — напоминания считаются заново
            c.execute("UPDATE lessons SET reminded=0, scheduled_at=? WHERE id=?", (now_ms(), r["id"]))
        if sids is not None:
            _set_participants(c, r["id"], sids)
        # edit ДОБАВЛЯЕТ файлы конспекта (лимит общий с существующими)
        save_files(c, "lesson", r["id"], user["id"], b.get("files"))
    link = {"courseId": course["id"], "tab": "schedule"}
    audience = sids if sids is not None else _participants(c, l["id"])
    for sid in ([] if b.get("silent") is True else audience):
        if len(targets) == 1:
            notify(c, sid, f"Занятие по курсу «{course['title']}» перенесено: «{topic}» — {fmt_dt(date, tm)}.", "lesson", link)
        else:
            notify(c, sid, f"Серия занятий по курсу «{course['title']}» изменена: {len(targets)} шт. начиная с {fmt_dt(date, tm)}.", "lesson", link)
    return {"ok": True, "count": len(targets)}


def set_status(ctx):
    """Отметка «Отменено»/«Перенесено» (status) или её снятие (null/'')."""
    c, b = ctx.c, ctx.body
    user = ctx.auth()
    l = c.execute("SELECT * FROM lessons WHERE id=?", (str(b.get("id") or ""),)).fetchone()
    if not l:
        raise ApiError("Занятие не найдено", 404)
    course = course_or_404(c, l["course_id"], user, tutor_only=True)
    raw = b.get("status")
    status = None if raw is None or raw == "" else str(raw)
    if status not in (None, "cancelled", "rescheduled"):
        raise ApiError("Некорректный статус занятия", 400)
    c.execute("UPDATE lessons SET status=? WHERE id=?", (status, l["id"]))
    if status is None and l["status"]:
        c.execute("UPDATE lessons SET scheduled_at=? WHERE id=?", (now_ms(), l["id"]))
    link = {"courseId": course["id"], "tab": "schedule"}
    label = {"cancelled": "отменено", "rescheduled": "перенесено"}.get(status)
    for sid in ([] if b.get("silent") is True else _participants(c, l["id"])):
        if label:
            notify(c, sid,
                   f"Занятие «{l['topic']}» ({fmt_dt(l['date'], l['time'])}) по курсу «{course['title']}» отмечено: {label}.",
                   "lesson", link)
        else:
            notify(c, sid,
                   f"Отметка с занятия «{l['topic']}» ({fmt_dt(l['date'], l['time'])}) по курсу «{course['title']}» снята.",
                   "lesson", link)
    return {"ok": True, "status": status}


def delete_lesson(ctx):
    c = ctx.c
    user = ctx.auth()
    l = c.execute("SELECT * FROM lessons WHERE id=?", (ctx.params["id"],)).fetchone()
    if not l:
        raise ApiError("Занятие не найдено", 404)
    course = course_or_404(c, l["course_id"], user, tutor_only=True)
    sids = _participants(c, l["id"])
    fids = [r["id"] for r in c.execute(
        "SELECT id FROM files WHERE owner_type='lesson' AND owner_id=?", (l["id"],))]
    delete_file_rows(c, fids)
    c.execute("DELETE FROM lesson_students WHERE lesson_id=?", (l["id"],))
    c.execute("DELETE FROM lessons WHERE id=?", (l["id"],))
    # у DELETE нет тела — флаг «тихо» приходит в query (?silent=1)
    for sid in ([] if ctx.query.get("silent") == ["1"] else sids):
        notify(c, sid,
               f"Занятие «{l['topic']}» ({fmt_dt(l['date'], l['time'])}) по курсу «{course['title']}» отменено.",
               "lesson", {"courseId": course["id"], "tab": "schedule"})
    return {"ok": True}
