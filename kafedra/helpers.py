"""Общие утилиты: ошибки, валидация, файлы, версии сдач, уведомления."""
import base64
import datetime
import json
import os
import re
import secrets
import time

from . import config


class ApiError(Exception):
    """Ошибка API → JSON {"error": ...} с HTTP-кодом code."""

    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


class RawResponse:
    """Не-JSON ответ (например, скачивание файла): тело + заголовки.

    path — файл на диске для стриминга вместо data (data тогда None).
    """

    def __init__(self, data, ctype, headers=None, path=None):
        self.data = data
        self.ctype = ctype
        self.headers = headers or {}
        self.path = path


def now_ms():
    return int(time.time() * 1000)


def uid():
    return secrets.token_hex(5) + format(now_ms(), "x")[-4:]


# ---------- валидация на границе API ----------
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME_RE = re.compile(r"\d{2}:\d{2}")


def valid_date(s):
    """Календарно-валидная дата YYYY-MM-DD (regex + fromisoformat)."""
    if not _DATE_RE.fullmatch(s):
        return False
    try:
        datetime.date.fromisoformat(s)
        return True
    except ValueError:
        return False


def valid_time(s):
    """Валидное время HH:MM (regex + проверка диапазона часов/минут)."""
    if not _TIME_RE.fullmatch(s):
        return False
    try:
        datetime.time.fromisoformat(s)
        return True
    except ValueError:
        return False


def to_int(value, error="Некорректное число"):
    """int(value) с ApiError(400) вместо TypeError/ValueError (500)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError(error)


# ---------- пользователи / курсы ----------
INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def gen_invite_code(c):
    """6-символьный код, уникальный среди courses.code, users.tutor_code и users.tg_code."""
    while True:
        code = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(6))
        if (not c.execute("SELECT 1 FROM courses WHERE code=?", (code,)).fetchone()
                and not c.execute("SELECT 1 FROM users WHERE tutor_code=?", (code,)).fetchone()
                and not c.execute("SELECT 1 FROM users WHERE tg_code=?", (code,)).fetchone()):
            return code


def linked(c, tutor_id, student_id):
    return c.execute("SELECT * FROM teacher_links WHERE tutor_id=? AND student_id=?",
                     (tutor_id, student_id)).fetchone()


def pub_user(r):
    return {"id": r["id"], "name": r["name"], "email": r["email"],
            "role": r["role"], "createdAt": r["created_at"]}


def course_or_404(c, cid, user=None, tutor_only=False):
    course = c.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
    if not course or course["archived"]:
        raise ApiError("Курс не найден", 404)
    if tutor_only and course["tutor_id"] != user["id"]:
        raise ApiError("Это курс другого репетитора", 403)
    return course


def enrolled(c, cid, sid):
    return c.execute("SELECT 1 FROM enrollments WHERE course_id=? AND student_id=?",
                     (cid, sid)).fetchone()


# ---------- уведомления ----------
def notify(c, user_id, text, kind="info", link=None):
    if not user_id:
        return
    c.execute("INSERT INTO notifications VALUES(?,?,?,?,?,?,?)",
              (uid(), user_id, text, kind, 0, now_ms(),
               json.dumps(link) if link else None))


def notify_hw(c, course, hw, student_id):
    """Уведомление о ДЗ — единый формат создания/переназначения/авто-выдачи.

    hw — строка homeworks (или dict с id/title/due/kind).
    """
    nfiles = c.execute("SELECT COUNT(*) FROM files WHERE owner_type='hw' AND owner_id=?",
                       (hw["id"],)).fetchone()[0]
    label = "Тест" if hw["kind"] == "test" else "Новое ДЗ"
    notify(c, student_id,
           f"{label} по курсу «{course['title']}»: «{hw['title']}». Дедлайн {hw['due'].replace('T', ' ')}."
           + (f" Файлов: {nfiles}." if nfiles else ""),
           "hw", {"courseId": course["id"], "tab": "hw", "hwId": hw["id"]})


# ---------- файлы ----------
MAX_FILES = 5
MAX_FILE_SIZE = 10 * 1024 * 1024


def file_meta(c, owner_type, owner_id):
    return [{"id": r["id"], "name": r["name"], "size": r["size"], "mime": r["mime"]}
            for r in c.execute(
                "SELECT id,name,size,mime FROM files WHERE owner_type=? AND owner_id=? ORDER BY uploaded_at",
                (owner_type, owner_id))]


def save_files(c, owner_type, owner_id, uploader, items):
    """Файлы на диск (uploads/<id>), метаданные в SQLite (storage='disk').

    Сначала валидируются ВСЕ элементы, затем запись — чтобы отказ не
    оставлял осиротевших файлов на диске.
    """
    items = items or []
    existing = c.execute("SELECT COUNT(*) FROM files WHERE owner_type=? AND owner_id=?",
                         (owner_type, owner_id)).fetchone()[0]
    if existing + len(items) > MAX_FILES:
        raise ApiError(f"Не больше {MAX_FILES} файлов")
    prepared = []
    for it in items:
        name = os.path.basename(str(it.get("name") or "file"))[:120]
        try:
            data = base64.b64decode(str(it.get("data") or ""), validate=True)
        except Exception:
            raise ApiError(f"Некорректные данные файла «{name}»")
        if not data:
            raise ApiError(f"Пустой файл «{name}»")
        if len(data) > MAX_FILE_SIZE:
            raise ApiError(f"Файл «{name}» больше 10 МБ")
        prepared.append((uid(), name, str(it.get("mime") or "application/octet-stream"), data))
    if prepared:
        uploads = config.uploads_dir()
        os.makedirs(uploads, exist_ok=True)
        for fid, name, mime, data in prepared:
            with open(os.path.join(uploads, fid), "wb") as f:
                f.write(data)
            c.execute("INSERT INTO files VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (fid, owner_type, owner_id, name, mime,
                       len(data), b"", uploader, now_ms(), "disk"))


def delete_file_rows(c, ids):
    """Удалить строки files вместе с копиями на диске."""
    for fid in ids:
        r = c.execute("SELECT storage FROM files WHERE id=?", (fid,)).fetchone()
        if not r:
            continue
        c.execute("DELETE FROM files WHERE id=?", (fid,))
        if r["storage"] == "disk":
            try:
                os.unlink(os.path.join(config.uploads_dir(), fid))
            except FileNotFoundError:
                pass


# ---------- версии сдач ----------
def sub_versions(c, sub):
    rows = c.execute("SELECT * FROM submission_versions WHERE sub_id=? ORDER BY idx",
                     (sub["id"],)).fetchall()
    if rows:
        return [{"idx": r["idx"], "text": r["text"], "createdAt": r["created_at"],
                 "grade": r["grade"], "comment": r["comment"],
                 "files": json.loads(r["files"])} for r in rows]
    return [{"idx": 1, "text": sub["text"], "createdAt": sub["submitted_at"],
             "grade": sub["grade"], "comment": sub["comment"],
             "files": [f["name"] for f in file_meta(c, "submission", sub["id"])]}]


def ensure_baseline_version(c, sub):
    if c.execute("SELECT 1 FROM submission_versions WHERE sub_id=?", (sub["id"],)).fetchone():
        return
    names = [f["name"] for f in file_meta(c, "submission", sub["id"])]
    c.execute("INSERT INTO submission_versions VALUES(?,?,?,?,?,?,?,?)",
              (uid(), sub["id"], 1, sub["text"], sub["submitted_at"], sub["grade"],
               sub["comment"], json.dumps(names, ensure_ascii=False)))


# ---------- напоминания ----------
def fmt_dt(date_s, time_s):
    d = datetime.date.fromisoformat(date_s)
    months = ["янв", "фев", "мар", "апр", "мая", "июн",
              "июл", "авг", "сен", "окт", "ноя", "дек"]
    return f"{d.day} {months[d.month - 1]} в {time_s}"


def run_reminders(c):
    now = datetime.datetime.now()
    rows = c.execute("SELECT * FROM lessons WHERE reminded=0").fetchall()
    for l in rows:
        try:
            t = datetime.datetime.fromisoformat(f"{l['date']}T{l['time']}:00")
        except ValueError:
            continue
        delta = (t - now).total_seconds()
        if 0 < delta <= 86400:
            c.execute("UPDATE lessons SET reminded=1 WHERE id=?", (l["id"],))
            course = c.execute("SELECT * FROM courses WHERE id=?", (l["course_id"],)).fetchone()
            if not course or course["archived"]:
                continue
            sids = [r["student_id"] for r in c.execute(
                "SELECT student_id FROM lesson_students WHERE lesson_id=?", (l["id"],))]
            when = fmt_dt(l["date"], l["time"])
            link = {"courseId": course["id"], "tab": "schedule"}
            for sid in sids:
                notify(c, sid,
                       f"Напоминание: занятие «{l['topic']}» по курсу «{course['title']}» — {when}.",
                       "lesson", link)
            names = ", ".join(r["name"] for r in c.execute(
                f"SELECT name FROM users WHERE id IN ({','.join('?' * len(sids))})", sids)) if sids else ""
            word = "учеником" if len(sids) <= 1 else "учениками"
            notify(c, course["tutor_id"],
                   f"Скоро занятие с {word} {names}: «{l['topic']}», {when}.",
                   "lesson", link)


def run_lesson_hw(c):
    """Авто-выдача ДЗ, привязанных к уроку, при начале урока.

    Вызывается вместе с run_reminders на каждом /api/state. Для каждого ДЗ
    с lesson_id и lesson_issued=0: если урок начался (дата/время <= now),
    не отменён и курс не архивный — выдаём всем lesson_students (hw_students),
    переводим student_id в 'none' и уведомляем каждого. Флаг lesson_issued
    защищает от повтора; пропущенные (будущий/отменённый урок) ждут следующего вызова.
    """
    now = datetime.datetime.now()
    for hw in c.execute(
            "SELECT * FROM homeworks WHERE lesson_id IS NOT NULL AND lesson_issued=0").fetchall():
        l = c.execute("SELECT * FROM lessons WHERE id=?", (hw["lesson_id"],)).fetchone()
        if not l:
            continue
        course = c.execute("SELECT * FROM courses WHERE id=?", (hw["course_id"],)).fetchone()
        if not course or course["archived"] or l["status"] == "cancelled":
            continue
        try:
            t = datetime.datetime.fromisoformat(f"{l['date']}T{l['time']}:00")
        except ValueError:
            continue
        if t > now:
            continue
        for r in c.execute("SELECT student_id FROM lesson_students WHERE lesson_id=?", (l["id"],)):
            c.execute("INSERT OR IGNORE INTO hw_students(hw_id,student_id) VALUES(?,?)",
                      (hw["id"], r["student_id"]))
            notify_hw(c, course, hw, r["student_id"])
        c.execute("UPDATE homeworks SET student_id='none', lesson_issued=1 WHERE id=?", (hw["id"],))


# ---------- оплаченные занятия ----------
def lessons_done(c, cid, sid):
    """Пройденные занятия: дата/время в прошлом, без отметки cancelled/rescheduled."""
    now = datetime.datetime.now()
    n = 0
    for l in c.execute(
            "SELECT l.date,l.time FROM lessons l JOIN lesson_students ls ON ls.lesson_id=l.id"
            " WHERE l.course_id=? AND ls.student_id=? AND l.status IS NULL",
            (cid, sid)):
        try:
            t = datetime.datetime.fromisoformat(f"{l['date']}T{l['time']}:00")
        except ValueError:
            continue
        if t <= now:
            n += 1
    return n


def remaining_paid(c, link):
    """Остаток оплаченных по связи репетитор↔ученик.

    paid − пройденные занятия ученика во ВСЕХ курсах этого репетитора;
    None, если paid не задано.
    """
    if link["paid"] is None:
        return None
    done = sum(lessons_done(c, r["id"], link["student_id"])
               for r in c.execute("SELECT id FROM courses WHERE tutor_id=?",
                                  (link["tutor_id"],)))
    return link["paid"] - done


def run_paid_alerts(c):
    """Уведомления при остатке 3, 1 и <=0 — однократно на порог и связь.

    Вызывается вместе с run_reminders на каждом /api/state. Высланные пороги
    хранятся в teacher_links.paid_alerts; при установке/изменении paid сбрасываются.
    Получатели — обе стороны связи: репетитор и ученик.
    """
    for link in c.execute("SELECT * FROM teacher_links WHERE paid IS NOT NULL").fetchall():
        rem = remaining_paid(c, link)
        threshold = rem if rem in (3, 1) else (0 if rem <= 0 else None)
        if threshold is None:
            continue
        sent = {s for s in (link["paid_alerts"] or "").split(",") if s}
        if str(threshold) in sent:
            continue
        student = c.execute("SELECT * FROM users WHERE id=?", (link["student_id"],)).fetchone()
        sname = student["name"] if student else ""
        if threshold == 0:
            notify(c, link["tutor_id"],
                   f"У ученика {sname} закончились оплаченные занятия — оплатите абонемент.",
                   "paid", {"tab": "students"})
            notify(c, link["student_id"],
                   "Оплаченные занятия закончились — оплатите абонемент.",
                   "paid")
        else:
            word = "оплаченное занятие" if rem == 1 else "оплаченных занятия"
            notify(c, link["tutor_id"],
                   f"У ученика {sname} осталось {rem} {word}.",
                   "paid", {"tab": "students"})
            notify(c, link["student_id"],
                   f"Осталось {rem} {word}.",
                   "paid")
        sent.add(str(threshold))
        c.execute("UPDATE teacher_links SET paid_alerts=? WHERE id=?",
                  (",".join(sorted(sent)), link["id"]))
