"""Схема SQLite (17 таблиц) и подключение."""
import os
import sqlite3

from .auth import SESSION_TTL_MS
from .config import DB_PATH, uploads_dir
from .helpers import gen_invite_code, now_ms

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  pass TEXT NOT NULL, role TEXT NOT NULL, created_at INTEGER NOT NULL,
  tutor_code TEXT, tg_code TEXT);
CREATE TABLE IF NOT EXISTS teacher_links(
  id TEXT PRIMARY KEY, tutor_id TEXT NOT NULL, student_id TEXT NOT NULL,
  created_at INTEGER NOT NULL, paid INTEGER, paid_alerts TEXT,
  UNIQUE(tutor_id, student_id));
CREATE TABLE IF NOT EXISTS courses(
  id TEXT PRIMARY KEY, tutor_id TEXT NOT NULL, title TEXT NOT NULL,
  subject TEXT NOT NULL, descr TEXT NOT NULL DEFAULT '', code TEXT UNIQUE NOT NULL,
  created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS enrollments(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  joined_at INTEGER NOT NULL, paid INTEGER, paid_alerts TEXT,
  UNIQUE(course_id, student_id));
CREATE TABLE IF NOT EXISTS lessons(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  date TEXT NOT NULL, time TEXT NOT NULL, duration INTEGER NOT NULL,
  topic TEXT NOT NULL, reminded INTEGER NOT NULL DEFAULT 0,
  series_id TEXT, series_idx INTEGER NOT NULL DEFAULT 0, status TEXT);
CREATE TABLE IF NOT EXISTS lesson_reminders(
  lesson_id TEXT NOT NULL, user_id TEXT NOT NULL, hours INTEGER NOT NULL,
  starts TEXT NOT NULL, sent_at INTEGER NOT NULL,
  UNIQUE(lesson_id, user_id, hours, starts));
CREATE TABLE IF NOT EXISTS lesson_students(
  lesson_id TEXT NOT NULL, student_id TEXT NOT NULL,
  UNIQUE(lesson_id, student_id));
CREATE TABLE IF NOT EXISTS homeworks(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, title TEXT NOT NULL,
  descr TEXT NOT NULL, due TEXT NOT NULL, student_id TEXT,
  created_at INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'text',
  allow_edit TEXT NOT NULL DEFAULT 'until_grade',
  lesson_id TEXT, lesson_issued INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS hw_students(
  hw_id TEXT NOT NULL, student_id TEXT NOT NULL,
  PRIMARY KEY(hw_id, student_id));
CREATE TABLE IF NOT EXISTS questions(
  id TEXT PRIMARY KEY, hw_id TEXT NOT NULL, idx INTEGER NOT NULL, text TEXT NOT NULL,
  qtype TEXT NOT NULL DEFAULT 'input', correct TEXT NOT NULL DEFAULT '',
  options TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS files(
  id TEXT PRIMARY KEY, owner_type TEXT NOT NULL, owner_id TEXT NOT NULL,
  name TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
  data BLOB NOT NULL, uploader_id TEXT NOT NULL, uploaded_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS submissions(
  id TEXT PRIMARY KEY, hw_id TEXT NOT NULL, student_id TEXT NOT NULL,
  text TEXT NOT NULL, submitted_at INTEGER NOT NULL, grade INTEGER,
  comment TEXT NOT NULL DEFAULT '', graded_at INTEGER, edits INTEGER NOT NULL DEFAULT 0,
  UNIQUE(hw_id, student_id));
CREATE TABLE IF NOT EXISTS submission_versions(
  id TEXT PRIMARY KEY, sub_id TEXT NOT NULL, idx INTEGER NOT NULL,
  text TEXT NOT NULL, created_at INTEGER NOT NULL, grade INTEGER,
  comment TEXT NOT NULL DEFAULT '', files TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS notifications(
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, text TEXT NOT NULL, kind TEXT NOT NULL,
  read INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, link TEXT);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tg_links(
  id TEXT PRIMARY KEY, chat_id INTEGER NOT NULL UNIQUE, student_id TEXT NOT NULL,
  mode TEXT, name TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tg_sent(
  key TEXT PRIMARY KEY, sent_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tg_meta(
  key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def conn(db_path=None):
    c = sqlite3.connect(db_path or DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


def init_db(db_path=None):
    """Создать схему и применить мягкие миграции колонок (идемпотентно)."""
    c = conn(db_path)
    try:
        c.executescript(SCHEMA)
        cols = [r[1] for r in c.execute("PRAGMA table_info(homeworks)")]
        if "kind" not in cols:
            c.execute("ALTER TABLE homeworks ADD COLUMN kind TEXT NOT NULL DEFAULT 'text'")
        qcols = [r[1] for r in c.execute("PRAGMA table_info(questions)")]
        for col, ddl in [("qtype", "TEXT NOT NULL DEFAULT 'input'"),
                         ("correct", "TEXT NOT NULL DEFAULT ''"),
                         ("options", "TEXT NOT NULL DEFAULT '[]'")]:
            if col not in qcols:
                c.execute(f"ALTER TABLE questions ADD COLUMN {col} {ddl}")
        hcols = [r[1] for r in c.execute("PRAGMA table_info(homeworks)")]
        if "allow_edit" not in hcols:
            c.execute("ALTER TABLE homeworks ADD COLUMN allow_edit TEXT NOT NULL DEFAULT 'until_grade'")
        # ДЗ к уроку: lesson_id + флаг авто-выдачи; набор учеников — hw_students
        if "lesson_id" not in hcols:
            c.execute("ALTER TABLE homeworks ADD COLUMN lesson_id TEXT")
        if "lesson_issued" not in hcols:
            c.execute("ALTER TABLE homeworks ADD COLUMN lesson_issued INTEGER NOT NULL DEFAULT 0")
        scols = [r[1] for r in c.execute("PRAGMA table_info(submissions)")]
        if "edits" not in scols:
            c.execute("ALTER TABLE submissions ADD COLUMN edits INTEGER NOT NULL DEFAULT 0")
        lcols = [r[1] for r in c.execute("PRAGMA table_info(lessons)")]
        if "series_id" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN series_id TEXT")
        if "series_idx" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN series_idx INTEGER NOT NULL DEFAULT 0")
        if "status" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN status TEXT")
        # архив курсов: «удаление» = archived=1, данные не трогаем
        ccols = [r[1] for r in c.execute("PRAGMA table_info(courses)")]
        if "archived" not in ccols:
            c.execute("ALTER TABLE courses ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        # групповые занятия: участники в lesson_students; lessons.student_id
        # остаётся (dormant, NOT NULL — первый ученик). Перенос идемпотентен.
        c.execute("INSERT OR IGNORE INTO lesson_students(lesson_id,student_id) SELECT id, student_id FROM lessons")
        # оплаченные занятия: paid (NULL = не задано), paid_alerts — высланные пороги.
        # Колонки enrollments добавляются для совместимости, но больше не используются
        # (dormant, как files.data): счётчик живёт на связи репетитор↔ученик.
        ecols = [r[1] for r in c.execute("PRAGMA table_info(enrollments)")]
        if "paid" not in ecols:
            c.execute("ALTER TABLE enrollments ADD COLUMN paid INTEGER")
        if "paid_alerts" not in ecols:
            c.execute("ALTER TABLE enrollments ADD COLUMN paid_alerts TEXT")
        tcols = [r[1] for r in c.execute("PRAGMA table_info(teacher_links)")]
        if "paid" not in tcols:
            c.execute("ALTER TABLE teacher_links ADD COLUMN paid INTEGER")
        if "paid_alerts" not in tcols:
            c.execute("ALTER TABLE teacher_links ADD COLUMN paid_alerts TEXT")
        # перенос значений: link.paid = сумма enrollments.paid по курсам ЭТОГО
        # репетитора (только не-NULL; все NULL → paid NULL). Маркер link.paid IS NULL
        # защищает от повторного суммирования; старые колонки enrollments не чистим.
        c.execute("""
            UPDATE teacher_links SET paid=(
                SELECT SUM(e.paid) FROM enrollments e
                JOIN courses co ON co.id=e.course_id
                WHERE co.tutor_id=teacher_links.tutor_id
                  AND e.student_id=teacher_links.student_id AND e.paid IS NOT NULL)
            WHERE paid IS NULL AND EXISTS(
                SELECT 1 FROM enrollments e
                JOIN courses co ON co.id=e.course_id
                WHERE co.tutor_id=teacher_links.tutor_id
                  AND e.student_id=teacher_links.student_id AND e.paid IS NOT NULL)""")
        # сессии: TTL (expires_at); старым строкам — TTL от created_at
        scols = [r[1] for r in c.execute("PRAGMA table_info(sessions)")]
        if "expires_at" not in scols:
            c.execute("ALTER TABLE sessions ADD COLUMN expires_at INTEGER")
        c.execute("UPDATE sessions SET expires_at=created_at+? WHERE expires_at IS NULL",
                  (SESSION_TTL_MS,))
        c.execute("DELETE FROM sessions WHERE expires_at IS NOT NULL AND expires_at<?",
                  (now_ms(),))
        # личный код ученика для привязки Telegram-бота (генерируется лениво
        # в /api/state и при регистрации); колонка — до gen_invite_code ниже
        ucols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        if "tg_code" not in ucols:
            c.execute("ALTER TABLE users ADD COLUMN tg_code TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_tg_code ON users(tg_code)")
        # свой промт ДЗ репетитора (NULL = стандартный текст во фронтенде)
        ucols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        if "hw_prompt" not in ucols:
            c.execute("ALTER TABLE users ADD COLUMN hw_prompt TEXT")
        # пороги напоминаний о занятиях (NULL = по умолчанию)
        ucols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        if "remind_hours" not in ucols:
            c.execute("ALTER TABLE users ADD COLUMN remind_hours TEXT")
        # когда назначено/перенесено: пороги раньше этого момента не шлются
        lcols = [r[1] for r in c.execute("PRAGMA table_info(lessons)")]
        if "scheduled_at" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN scheduled_at INTEGER NOT NULL DEFAULT 0")
            c.execute("UPDATE lessons SET scheduled_at=?", (now_ms(),))
        # код репетитора для привязки учеников; старым репетиторам — генерируем
        ucols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        if "tutor_code" not in ucols:
            c.execute("ALTER TABLE users ADD COLUMN tutor_code TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_tutor_code ON users(tutor_code)")
        for r in c.execute("SELECT id FROM users WHERE role='tutor' AND tutor_code IS NULL").fetchall():
            c.execute("UPDATE users SET tutor_code=? WHERE id=?", (gen_invite_code(c), r["id"]))
        # файлы: BLOB → диск (storage='disk', data пустой)
        fcols = [r[1] for r in c.execute("PRAGMA table_info(files)")]
        if "storage" not in fcols:
            c.execute("ALTER TABLE files ADD COLUMN storage TEXT NOT NULL DEFAULT 'blob'")
        migrate_files(c, uploads_dir(db_path))
        c.commit()
    finally:
        c.close()


def migrate_files(c, uploads):
    """Идемпотентный перенос BLOB-файлов на диск: storage='blob' → 'disk'.

    Уже мигрированные строки (storage='disk') не трогаются. Если файл на
    диске уже есть (сбой между записью и UPDATE) — он сохраняется.
    """
    rows = c.execute("SELECT id,data FROM files WHERE storage='blob' AND length(data)>0").fetchall()
    if not rows:
        return
    os.makedirs(uploads, exist_ok=True)
    for r in rows:
        path = os.path.join(uploads, r["id"])
        if not os.path.exists(path):
            with open(path, "wb") as f:
                f.write(r["data"])
        c.execute("UPDATE files SET storage='disk', data=X'' WHERE id=?", (r["id"],))
