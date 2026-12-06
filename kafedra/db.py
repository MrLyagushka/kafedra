"""Схема SQLite (11 таблиц) и подключение."""
import sqlite3

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  pass TEXT NOT NULL, role TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS courses(
  id TEXT PRIMARY KEY, tutor_id TEXT NOT NULL, title TEXT NOT NULL,
  subject TEXT NOT NULL, descr TEXT NOT NULL DEFAULT '', code TEXT UNIQUE NOT NULL,
  created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS enrollments(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  joined_at INTEGER NOT NULL, UNIQUE(course_id, student_id));
CREATE TABLE IF NOT EXISTS lessons(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, student_id TEXT NOT NULL,
  date TEXT NOT NULL, time TEXT NOT NULL, duration INTEGER NOT NULL,
  topic TEXT NOT NULL, reminded INTEGER NOT NULL DEFAULT 0,
  series_id TEXT, series_idx INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS homeworks(
  id TEXT PRIMARY KEY, course_id TEXT NOT NULL, title TEXT NOT NULL,
  descr TEXT NOT NULL, due TEXT NOT NULL, student_id TEXT,
  created_at INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'text',
  allow_edit TEXT NOT NULL DEFAULT 'until_grade');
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
        scols = [r[1] for r in c.execute("PRAGMA table_info(submissions)")]
        if "edits" not in scols:
            c.execute("ALTER TABLE submissions ADD COLUMN edits INTEGER NOT NULL DEFAULT 0")
        lcols = [r[1] for r in c.execute("PRAGMA table_info(lessons)")]
        if "series_id" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN series_id TEXT")
        if "series_idx" not in lcols:
            c.execute("ALTER TABLE lessons ADD COLUMN series_idx INTEGER NOT NULL DEFAULT 0")
        c.commit()
    finally:
        c.close()
