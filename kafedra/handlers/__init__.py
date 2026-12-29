"""Таблица маршрутов {(method, path): handler} + динамические пути.

Обработчик — функция handler(ctx: Ctx) → dict (JSON 200) или RawResponse.
Ошибки поднимаются как ApiError и единообразно обрабатываются диспетчером в server.py.
"""
import re

from . import (auth, courses, files, homeworks, lessons, notifications,
               state, submissions)

ROUTES = {
    ("POST", "/api/register"): auth.register,
    ("POST", "/api/login"): auth.login,
    ("POST", "/api/logout"): auth.logout,
    ("POST", "/api/profile"): auth.profile,
    ("POST", "/api/tg-code-regen"): auth.tg_code_regen,
    ("POST", "/api/tg-unlink"): auth.tg_unlink,
    ("POST", "/api/reminders"): auth.reminders,
    ("POST", "/api/demo"): auth.demo,
    ("POST", "/api/migrate"): auth.migrate,
    ("GET", "/api/state"): state.get_state,
    ("POST", "/api/courses"): courses.create_course,
    ("POST", "/api/courses/edit"): courses.edit_course,
    ("POST", "/api/courses/delete"): courses.delete_course,
    ("POST", "/api/join"): courses.join,
    ("POST", "/api/assign-student"): courses.assign_student,
    ("POST", "/api/unlink-student"): courses.unlink_student,
    ("POST", "/api/remove-student"): courses.remove_student,
    ("POST", "/api/students/paid"): courses.set_paid,
    ("POST", "/api/lessons"): lessons.create_lessons,
    ("POST", "/api/lessons/edit"): lessons.edit_lesson,
    ("POST", "/api/lessons/status"): lessons.set_status,
    ("POST", "/api/homeworks"): homeworks.create_homework,
    ("POST", "/api/homework-desc"): homeworks.update_homework_desc,
    ("POST", "/api/homework-assign"): homeworks.reassign_homework,
    ("POST", "/api/homework-lesson"): homeworks.link_homework_lesson,
    ("POST", "/api/homework-delete"): homeworks.delete_homework,
    ("POST", "/api/hw-prompt"): homeworks.set_hw_prompt,
    ("POST", "/api/submissions"): submissions.submit,
    ("POST", "/api/grade"): submissions.grade,
    ("POST", "/api/notifications/read"): notifications.mark_read,
}

# Динамические пути: (method, regex, handler); группа 1 → params["id"].
DYNAMIC = [
    ("GET", re.compile(r"/api/files/([\w-]+)"), files.download),
    ("DELETE", re.compile(r"/api/lessons/([\w-]+)"), lessons.delete_lesson),
]


def resolve(method, path):
    """(handler, params) или (None, {}) если маршрут не найден."""
    handler = ROUTES.get((method, path))
    if handler:
        return handler, {}
    for m, rx, handler in DYNAMIC:
        if m == method:
            match = rx.fullmatch(path)
            if match:
                return handler, {"id": match.group(1)}
    return None, {}
