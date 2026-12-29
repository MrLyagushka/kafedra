"""Telegram-бот уведомлений — только stdlib (urllib + потоки).

Включается при KAFEDRA_TG_TOKEN. Два daemon-потока внутри процесса server.py:
long-polling getUpdates (команды /start, /mode, /stop, /help и кнопки режима)
и таймер ~60 с, проверяющий события независимо от открытого сайта.

Один чат привязан к одному пользователю (tg_links, chat_id UNIQUE;
student_id хранит id ученика ИЛИ репетитора). Режим: 'parent'/'student'
выбирается кнопками после /start КОД ученика; код репетитора сразу
привязывает в фиксированный режим 'tutor'.
События: родитель — остаток оплаченных 1 и <=0 (однократно на цикл оплаты,
сброс при изменении paid); ученик — дедлайн ДЗ через <=24 ч (однократно)
и просроченное несданное ДЗ (ежедневно в 12:00, до сдачи); репетитор —
сдачи ДЗ его учеников (только после привязки чата, ключ на попытку)
и остаток оплаченных 3/1/0 (однократно на цикл, сброс при изменении paid).
Высланные события — в tg_sent; ключ включает chat_id, поэтому несколько
чатов одного пользователя получают уведомления независимо.
"""
import datetime
import json
import threading
import time
import urllib.error
import urllib.request

from . import config, reminders
from .db import conn
from .helpers import fmt_dt, now_ms, remaining_paid, uid

TICK_SECONDS = 60
OVERDUE_HOUR = 12
POLL_TIMEOUT = 30
SENT_TTL_MS = 90 * 86400000

MODE_KEYBOARD = {"inline_keyboard": [[
    {"text": "Я родитель", "callback_data": "mode:parent"},
    {"text": "Я ученик", "callback_data": "mode:student"}]]}

HELP = ("Я шлю уведомления о занятиях и домашних заданиях.\n\n"
        "Команды:\n"
        "/start КОД — привязаться (код — в «Уведомлениях» на сайте Кафедры; "
        "код ученика — режимы родитель/ученик, код репетитора — уведомления о сдачах ДЗ и оплате)\n"
        "/mode — сменить режим (родитель / ученик)\n"
        "/stop — отвязать\n"
        "/help — эта справка")


class TgError(Exception):
    """Ошибка Telegram API; code — HTTP-код (403 = бот заблокирован)."""

    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


def api(token, method, **params):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=POLL_TIMEOUT + 10) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read())
        except Exception:
            raise TgError(f"HTTP {e.code}", e.code)
        raise TgError(data.get("description", f"HTTP {e.code}"), e.code)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise TgError(str(e))
    if not data.get("ok"):
        raise TgError(data.get("description", "ошибка Telegram API"))
    return data["result"]


def send(c, token, chat_id, text, reply_markup=None):
    params = {"chat_id": chat_id, "text": text}
    if reply_markup:
        params["reply_markup"] = reply_markup
    try:
        return api(token, "sendMessage", **params)
    except TgError as e:
        if e.code == 403:  # пользователь заблокировал бота — привязка мертва
            c.execute("DELETE FROM tg_links WHERE chat_id=?", (chat_id,))
            c.commit()
        raise


def _try_send(c, token, chat_id, text):
    """Отправка события: ошибка не роняет таймер; при неудаче ключ не
    маркируется — событие повторится на следующем тике."""
    try:
        send(c, token, chat_id, text)
        return True
    except TgError as e:
        print(f"TG: не отправлено в {chat_id}: {e}")
        return False


# ---------- команды и кнопки ----------
def _tg_name(from_user):
    parts = [from_user.get("first_name") or "", from_user.get("last_name") or ""]
    name = " ".join(p for p in parts if p).strip()
    return name or from_user.get("username") or str(from_user.get("id") or "Чат")


def _command(c, msg, chat_id, text):
    """DB-мутации привязки; возвращает (ответ, markup|None). Без отправок."""
    parts = text.split(maxsplit=1)
    cmd = parts[0].split("@")[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    link = c.execute("SELECT * FROM tg_links WHERE chat_id=?", (chat_id,)).fetchone()
    if cmd == "/start":
        if not arg:
            if link:
                return ("Вы уже привязаны. /mode — сменить режим, /stop — отвязать, /help — справка.", None)
            return ("Чтобы привязаться, отправьте /start КОД — код есть в «Уведомлениях» на сайте Кафедры.", None)
        user = c.execute("SELECT * FROM users WHERE tg_code=?", (arg.upper(),)).fetchone()
        if not user:
            return ("Код не найден. Проверьте код в «Уведомлениях» на сайте.", None)
        name = _tg_name(msg.get("from") or {})
        if user["role"] == "tutor":
            # код репетитора — фиксированный режим, без кнопок выбора
            if link:
                c.execute("UPDATE tg_links SET student_id=?, mode='tutor', name=? WHERE chat_id=?",
                          (user["id"], name, chat_id))
            else:
                c.execute("INSERT INTO tg_links(id,chat_id,student_id,mode,name,created_at) VALUES(?,?,?,?,?,?)",
                          (uid(), chat_id, user["id"], "tutor", name, now_ms()))
            return (f"Привязано к репетитору {user['name']}. Буду сообщать о сдачах ДЗ "
                    "и об остатке оплаченных занятий (3, 1, 0). /stop — отвязать.", None)
        if link:
            c.execute("UPDATE tg_links SET student_id=?, mode=NULL, name=? WHERE chat_id=?",
                      (user["id"], name, chat_id))
        else:
            c.execute("INSERT INTO tg_links(id,chat_id,student_id,mode,name,created_at) VALUES(?,?,?,?,?,?)",
                      (uid(), chat_id, user["id"], None, name, now_ms()))
        return (f"Привязано к ученику {user['name']}. Кто вы?", MODE_KEYBOARD)
    if cmd == "/mode":
        if not link:
            return ("Сначала привяжитесь: /start КОД (код — в «Уведомлениях» на сайте).", None)
        if link["mode"] == "tutor":
            return ("Режим репетитора фиксирован: сдачи ДЗ и остаток оплаченных занятий. /stop — отвязать.", None)
        return ("Выберите режим:", MODE_KEYBOARD)
    if cmd == "/stop":
        if not link:
            return ("Привязки нет — отключать нечего.", None)
        c.execute("DELETE FROM tg_links WHERE chat_id=?", (chat_id,))
        return ("Отвязано. Уведомления больше не приходят. /start КОД — привязаться снова.", None)
    if cmd == "/help":
        return (HELP, None)
    return ("Я только шлю уведомления. " + HELP, None)


def _mode_callback(c, cb):
    """DB-мутация режима; возвращает (текст подтверждения, message_id|None)."""
    chat_id = (cb.get("message") or {}).get("chat", {}).get("id")
    data = cb.get("data") or ""
    link = c.execute("SELECT * FROM tg_links WHERE chat_id=?", (chat_id,)).fetchone()
    if not link or link["mode"] == "tutor" or data not in ("mode:parent", "mode:student"):
        return (None, None)
    mode = data.split(":")[1]
    c.execute("UPDATE tg_links SET mode=? WHERE chat_id=?", (mode, chat_id))
    if mode == "parent":
        text = ("Режим: Родитель. Сообщу, когда останется 1 оплаченное занятие "
                "и когда оплаченные занятия закончатся.")
    else:
        text = ("Режим: Ученик. Сообщу о дедлайнах ДЗ (за 24 часа), "
                "о несданных ДЗ (ежедневно в 12:00) и о скорых занятиях.")
    return (text, (cb.get("message") or {}).get("message_id"))


def handle_update(c, token, upd):
    """Один апдейт getUpdates: мутации → commit → ответ в Telegram."""
    msg = upd.get("message") or {}
    chat_id = msg.get("chat", {}).get("id")
    text = (msg.get("text") or "").strip()
    if chat_id and text:
        reply, markup = _command(c, msg, chat_id, text)
        c.commit()
        if reply:
            send(c, token, chat_id, reply, reply_markup=markup)
        return
    cb = upd.get("callback_query")
    if cb:
        reply, message_id = _mode_callback(c, cb)
        c.commit()
        api(token, "answerCallbackQuery", callback_query_id=cb["id"])
        if reply:
            chat_id = cb["message"]["chat"]["id"]
            try:
                api(token, "editMessageText", chat_id=chat_id,
                    message_id=message_id, text=reply)
            except TgError:
                send(c, token, chat_id, reply)


# ---------- события таймера ----------
def _sent(c, key):
    return c.execute("SELECT 1 FROM tg_sent WHERE key=?", (key,)).fetchone()


def _mark(c, key):
    c.execute("INSERT OR IGNORE INTO tg_sent VALUES(?,?)", (key, now_ms()))


def _site_link():
    return f"\n{config.SITE_URL}" if config.SITE_URL else ""


def _parent_events(c, token, link, student):
    for tl in c.execute(
            "SELECT * FROM teacher_links WHERE student_id=? AND paid IS NOT NULL",
            (student["id"],)):
        rem = remaining_paid(c, tl)
        threshold = 1 if rem == 1 else (0 if rem <= 0 else None)
        if threshold is None:
            continue
        key = f"paid:{tl['id']}:{link['chat_id']}:{threshold}"
        if _sent(c, key):
            continue
        tutor = c.execute("SELECT name FROM users WHERE id=?", (tl["tutor_id"],)).fetchone()
        tname = tutor["name"] if tutor else ""
        if threshold == 1:
            text = f"📚 У ученика {student['name']} осталось 1 оплаченное занятие (репетитор {tname})."
        else:
            text = (f"⚠️ У ученика {student['name']} закончились оплаченные занятия — "
                    f"оплатите абонемент (репетитор {tname}).")
        if _try_send(c, token, link["chat_id"], text):
            _mark(c, key)


def _student_events(c, token, link, student, now):
    sid = student["id"]
    # ДЗ, видимые ученику: на весь курс (NULL + enrollment), лично ему, hw_students
    hws = c.execute(
        "SELECT h.* FROM homeworks h JOIN courses co ON co.id=h.course_id"
        " WHERE co.archived=0 AND ("
        " (h.student_id IS NULL AND EXISTS(SELECT 1 FROM enrollments e"
        "   WHERE e.course_id=h.course_id AND e.student_id=?))"
        " OR h.student_id=?"
        " OR EXISTS(SELECT 1 FROM hw_students hs WHERE hs.hw_id=h.id AND hs.student_id=?))",
        (sid, sid, sid)).fetchall()
    for hw in hws:
        try:
            due = datetime.datetime.fromisoformat(hw["due"])
        except ValueError:
            continue
        delta = (due - now).total_seconds()
        if delta > 86400:
            continue
        course = c.execute("SELECT title FROM courses WHERE id=?", (hw["course_id"],)).fetchone()
        when = fmt_dt(hw["due"][:10], hw["due"][11:16])
        if delta > 0:
            key = f"due24:{hw['id']}:{link['chat_id']}"
            if _sent(c, key):
                continue
            text = (f"⏰ Дедлайн через 24 часа: «{hw['title']}» по курсу «{course['title']}» — "
                    f"сдать до {when}.{_site_link()}")
            if _try_send(c, token, link["chat_id"], text):
                _mark(c, key)
        else:
            if c.execute("SELECT 1 FROM submissions WHERE hw_id=? AND student_id=?",
                         (hw["id"], sid)).fetchone():
                continue
            if now.hour < OVERDUE_HOUR:
                continue
            key = f"overdue:{hw['id']}:{link['chat_id']}:{now.date().isoformat()}"
            if _sent(c, key):
                continue
            text = (f"❗ Несданное ДЗ: «{hw['title']}» по курсу «{course['title']}» "
                    f"(дедлайн {when}). Пожалуйста, сдайте работу.{_site_link()}")
            if _try_send(c, token, link["chat_id"], text):
                _mark(c, key)


def _tutor_events(c, token, link, tutor):
    # оплаченные: 3/1/0, однократно на порог цикла оплаты (сброс в set_paid)
    for tl in c.execute(
            "SELECT * FROM teacher_links WHERE tutor_id=? AND paid IS NOT NULL",
            (tutor["id"],)):
        rem = remaining_paid(c, tl)
        threshold = rem if rem in (3, 1) else (0 if rem <= 0 else None)
        if threshold is None:
            continue
        key = f"paid:{tl['id']}:{link['chat_id']}:{threshold}"
        if _sent(c, key):
            continue
        student = c.execute("SELECT name FROM users WHERE id=?", (tl["student_id"],)).fetchone()
        sname = student["name"] if student else ""
        if threshold == 0:
            text = (f"⚠️ У ученика {sname} закончились оплаченные занятия — "
                    "напомните об оплате абонемента.")
        else:
            word = "оплаченное занятие" if rem == 1 else "оплаченных занятия"
            text = f"📚 У ученика {sname} осталось {rem} {word}."
        if _try_send(c, token, link["chat_id"], text):
            _mark(c, key)
    # сдачи ДЗ: только попытки после привязки чата; ключ на попытку (submitted_at)
    for sub in c.execute(
            "SELECT s.id, s.submitted_at, s.edits, h.title AS hw_title,"
            " co.title AS course_title, co.archived, u.name AS student_name"
            " FROM submissions s JOIN homeworks h ON h.id=s.hw_id"
            " JOIN courses co ON co.id=h.course_id JOIN users u ON u.id=s.student_id"
            " WHERE co.tutor_id=? AND s.submitted_at>=?",
            (tutor["id"], link["created_at"])):
        if sub["archived"]:
            continue
        key = f"sub:{sub['id']}:{link['chat_id']}:{sub['submitted_at']}"
        if _sent(c, key):
            continue
        verb = "изменил ответ и сдал повторно" if sub["edits"] > 0 else "сдал работу"
        text = (f"📥 {sub['student_name']} {verb} «{sub['hw_title']}» "
                f"по курсу «{sub['course_title']}» — проверьте.{_site_link()}")
        if _try_send(c, token, link["chat_id"], text):
            _mark(c, key)


def _lesson_events(c, token, chats, now):
    """«Скоро занятие» ученику и репетитору; родителям не шлётся."""
    for l, _course, user_id, hours, text in reminders.due(c, now):
        for link in chats:
            if link["student_id"] != user_id or link["mode"] not in ("student", "tutor"):
                continue
            key = f"remind:{link['chat_id']}:{l['id']}:{l['date']}T{l['time']}:{hours}"
            if not _sent(c, key) and _try_send(c, token, link["chat_id"], text + _site_link()):
                _mark(c, key)


def run_tg_events(c, token, now=None):
    """Один тик таймера: события по всем привязанным чатам с режимом."""
    now = now or datetime.datetime.now()
    for link in c.execute("SELECT * FROM tg_links WHERE mode IS NOT NULL").fetchall():
        user = c.execute("SELECT * FROM users WHERE id=?", (link["student_id"],)).fetchone()
        if not user:
            continue
        if link["mode"] == "tutor":
            _tutor_events(c, token, link, user)
        elif link["mode"] == "parent":
            _parent_events(c, token, link, user)
        else:
            _student_events(c, token, link, user, now)
    _lesson_events(c, token, c.execute("SELECT * FROM tg_links WHERE mode IS NOT NULL").fetchall(), now)
    c.execute("DELETE FROM tg_sent WHERE sent_at<?", (now_ms() - SENT_TTL_MS,))


# ---------- потоки ----------
def _poll_loop(token):
    while True:
        c = conn()
        try:
            row = c.execute("SELECT value FROM tg_meta WHERE key='offset'").fetchone()
            params = {"timeout": POLL_TIMEOUT,
                      "allowed_updates": ["message", "callback_query"]}
            if row:
                params["offset"] = int(row["value"])
            try:
                updates = api(token, "getUpdates", **params)
            except TgError as e:
                print(f"TG: getUpdates: {e}")
                time.sleep(5)
                continue
            for upd in updates:
                try:
                    handle_update(c, token, upd)
                except Exception as e:
                    print(f"TG: апдейт {upd.get('update_id')}: {e}")
                # offset переживает рестарт — команды не переигрываются
                c.execute("INSERT OR REPLACE INTO tg_meta VALUES('offset',?)",
                          (str(upd["update_id"] + 1),))
                c.commit()
        finally:
            c.close()


def _timer_loop(token):
    while True:
        time.sleep(TICK_SECONDS)
        c = conn()
        try:
            run_tg_events(c, token)
            c.commit()
        except Exception as e:
            print(f"TG: таймер: {e}")
        finally:
            c.close()


def start():
    """Запуск бота (из main server.py). Без токена — молча выключен."""
    token = config.TG_TOKEN
    if not token:
        return
    try:
        me = api(token, "getMe")
    except TgError as e:
        print(f"TG: бот не включён — токен не работает: {e}")
        return
    c = conn()
    try:
        c.execute("INSERT OR REPLACE INTO tg_meta VALUES('username',?)", (me["username"],))
        c.commit()
    finally:
        c.close()
    threading.Thread(target=_poll_loop, args=(token,), daemon=True, name="tg-poll").start()
    threading.Thread(target=_timer_loop, args=(token,), daemon=True, name="tg-timer").start()
    print(f"TG: бот @{me['username']} включён")
