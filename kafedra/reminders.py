"""Напоминания «Скоро занятие» за 24, 3 и 1 час.

Пороги каждый пользователь включает сам (users.remind_hours), по умолчанию
3 и 1 час. Сайт и Telegram берут события из due(), дедуп у каждого свой.
"""
import datetime
import threading
import time

from .db import conn
from .helpers import fmt_dt, notify, now_ms

HOURS = (24, 3, 1)
DEFAULT_HOURS = (3, 1)
TICK_SECONDS = 60
LEFT = {24: "через 24 часа", 3: "через 3 часа", 1: "через 1 час"}


def user_hours(user):
    """Включённые пороги: NULL — по умолчанию, '' — все выключены."""
    raw = user["remind_hours"]
    if raw is None:
        return DEFAULT_HOURS
    return tuple(h for h in HOURS if str(h) in raw.split(","))


def due(c, now=None):
    """(lesson, course, user_id, hours, text) — что пора напомнить сейчас.

    Действует только ближайшее к занятию окно (пропущенные более ранние не
    досылаются). Порог, наступивший раньше назначения/переноса, пропускается.
    """
    now = now or datetime.datetime.now()
    days = (now.date().isoformat(), (now.date() + datetime.timedelta(days=2)).isoformat())
    rows = c.execute(
        "SELECT * FROM lessons WHERE date BETWEEN ? AND ?"
        " AND (status IS NULL OR status='')", days).fetchall()
    for l in rows:
        try:
            start = datetime.datetime.fromisoformat(f"{l['date']}T{l['time']}:00")
        except ValueError:
            continue
        left = (start - now).total_seconds()
        if left <= 0:
            continue
        hours = next((h for h in sorted(HOURS) if left <= h * 3600), None)
        if hours is None:
            continue
        moment = start - datetime.timedelta(hours=hours)
        if moment.timestamp() * 1000 < (l["scheduled_at"] or 0):
            continue
        course = c.execute("SELECT * FROM courses WHERE id=?", (l["course_id"],)).fetchone()
        if not course or course["archived"]:
            continue
        students = c.execute(
            "SELECT u.* FROM lesson_students ls JOIN users u ON u.id=ls.student_id"
            " WHERE ls.lesson_id=?", (l["id"],)).fetchall()
        tutor = c.execute("SELECT * FROM users WHERE id=?", (course["tutor_id"],)).fetchone()
        head = f"Скоро занятие ({LEFT[hours]}): «{l['topic']}» по курсу «{course['title']}»"
        when = fmt_dt(l["date"], l["time"])
        for u in students:
            if hours in user_hours(u):
                yield l, course, u["id"], hours, f"{head} — {when}."
        if tutor and hours in user_hours(tutor):
            names = ", ".join(u["name"] for u in students)
            yield l, course, tutor["id"], hours, f"{head} — {when}. Участники: {names}."


def run_reminders(c, now=None):
    """Уведомления на сайте (колокольчик и браузер), по одному на порог."""
    for l, course, user_id, hours, text in due(c, now):
        cur = c.execute(
            "INSERT OR IGNORE INTO lesson_reminders(lesson_id,user_id,hours,starts,sent_at)"
            " VALUES(?,?,?,?,?)",
            (l["id"], user_id, hours, f"{l['date']}T{l['time']}", now_ms()))
        if cur.rowcount:
            c.execute("UPDATE lessons SET reminded=1 WHERE id=?", (l["id"],))
            notify(c, user_id, text, "lesson", {"courseId": course["id"], "tab": "schedule"})
    # занятия старше недели уже начались — их отметки больше не нужны
    c.execute("DELETE FROM lesson_reminders WHERE sent_at<?", (now_ms() - 7 * 86400000,))


def _loop():
    while True:
        c = conn()
        try:
            run_reminders(c)
            c.commit()
        except Exception as e:
            print(f"Напоминания: {e}")
        finally:
            c.close()
        time.sleep(TICK_SECONDS)


def start():
    """Фоновый таймер: напоминания приходят и без открытого сайта."""
    threading.Thread(target=_loop, daemon=True, name="reminders").start()
