/* Глобальное состояние + API-клиент.
   Модель данных и поведение повторяют index.html: db, currentUser, token,
   поллинг /api/state, автоперезагрузка по версии ассета, push-уведомления,
   миграция legacy localStorage. React подписывается через useSyncExternalStore. */
import { useSyncExternalStore } from "react";
import { lessonDT } from "./utils.js";

export const TOK_KEY = "kafedra.token.v1";
export const LEGACY_KEY = "kafedra.db.v1";

export const emptyDB = () => ({ users: [], courses: [], enrollments: [], lessons: [], homeworks: [], submissions: [], notifications: [], links: [] });

export let db = emptyDB();
export let currentUser = null;
export let token = localStorage.getItem(TOK_KEY);

export const state = {
  screen: "landing", authTab: "login", authRole: "tutor", view: "dash", courseId: null,
  tab: "students", bellOpen: false, menuOpen: false, schedFilter: "all",
  calView: "month", calAnchor: new Date(), calCourse: "all", calStudent: "all",
};

/* modal: null | { kind, ...args }; wide — широкий modal (проверка ДЗ) */
export let modal = null;
export let modalWide = false;
let modalOnClose = null;
export let toasts = [];
export const histOpen = new Set();

/* ---- подписка React ---- */
let version = 0;
const listeners = new Set();
export function emit() { version++; for (const l of listeners) l(); }
export function subscribe(l) { listeners.add(l); return () => listeners.delete(l); }
export function useStore() { return useSyncExternalStore(subscribe, () => version, () => version); }

export function setToken(t) { token = t; if (t) localStorage.setItem(TOK_KEY, t); else localStorage.removeItem(TOK_KEY); }
export function me() { return currentUser; }
/* начало сессии (demo/login/register): сбрасываем известные уведомления,
   чтобы первый refresh не отправил push по старым событиям */
export function startSession(t) { setToken(t); knownNotifs = null; }
export function endSession() { setToken(null); currentUser = null; }

/* ---- API ---- */
export async function api(path, body, method) {
  const r = await fetch(path, {
    method: method || (body ? "POST" : "GET"),
    headers: Object.assign({ "Content-Type": "application/json" }, token ? { Authorization: "Bearer " + token } : {}),
    body: body ? JSON.stringify(body) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) {
    setToken(null); currentUser = null;
    if (state.screen === "app") { state.authTab = "login"; go("auth"); }
    throw new Error(j.error || "Требуется вход");
  }
  if (!r.ok) throw new Error(j.error || "Ошибка сервера");
  return j;
}

/* ---- обёртки API ДЗ ---- */
/* students: массив id — замена набора получателей; строка — назначение одному */
export const assignHomework = (hwId, students) => api("/api/homework-assign",
  Array.isArray(students) ? { hwId, studentIds: students } : { hwId, studentId: students });
export const linkHomeworkLesson = (hwId, lessonId) => api("/api/homework-lesson", { hwId, lessonId });
export const deleteHomework = (hwId) => api("/api/homework-delete", { hwId });

let knownNotifs = null;
let assetVer = null;
export async function refresh() {
  const s = await api("/api/state");
  if (s.asset) {
    if (assetVer === null) assetVer = s.asset;
    else if (s.asset !== assetVer) { location.reload(); return; }
  }
  db = s.db; currentUser = s.me;
  window.db = db;
  if (knownNotifs === null) knownNotifs = new Set(db.notifications.map((n) => n.id));
  else {
    const fresh = db.notifications.filter((n) => !knownNotifs.has(n.id));
    fresh.forEach((n) => knownNotifs.add(n.id));
    if ("Notification" in window && Notification.permission === "granted")
      fresh.forEach((n) => { try { new Notification("Кафедра", { body: n.text, tag: "kafedra-" + n.id }); } catch (e) { /* ignore */ } });
  }
  emit();
}

/* ---- навигация ---- */
export function go(screen) {
  state.screen = screen;
  document.body.style.overflow = screen === "landing" ? "hidden" : "";
  emit();
  window.scrollTo(0, 0);
}

/* ---- toast ---- */
let toastId = 0;
export function toast(msg, isErr) {
  const id = ++toastId;
  toasts = [...toasts, { id, msg, isErr }];
  emit();
  setTimeout(() => { toasts = toasts.filter((t) => t.id !== id); emit(); }, 2900);
}

/* ---- modal ---- */
export function openModal(kind, args = {}, wide = false) {
  modal = { kind, ...args };
  modalWide = wide;
  document.body.style.overflow = "hidden";
  emit();
}
export function closeModal() {
  modal = null; modalWide = false;
  document.body.style.overflow = state.screen === "landing" ? "hidden" : "";
  emit();
  if (modalOnClose) { const f = modalOnClose; modalOnClose = null; f(); }
}
export function setModalOnClose(f) { modalOnClose = f; }

/* ---- селекторы (читают db) ---- */
export const userById = (id) => db.users.find((u) => u.id === id);
export const courseById = (id) => db.courses.find((c) => c.id === id);
export const enrolled = (cid) => db.enrollments.filter((e) => e.courseId === cid).map((e) => userById(e.studentId)).filter(Boolean);
export const myCourses = (u) => u.role === "tutor"
  ? db.courses.filter((c) => c.tutorId === u.id)
  : db.enrollments.filter((e) => e.studentId === u.id).map((e) => courseById(e.courseId)).filter(Boolean);
/* db.links может отсутствовать у старого сервера — подстраховываемся пустым массивом */
export const myTutors = (u) => (db.links || []).filter((l) => l.studentId === u.id).map((l) => userById(l.tutorId)).filter(Boolean);
export const linkedStudents = (tid) => (db.links || []).filter((l) => l.tutorId === tid).map((l) => userById(l.studentId)).filter(Boolean);
export const linkFor = (tid, sid) => (db.links || []).find((l) => l.tutorId === tid && l.studentId === sid);
export const addCandidates = (cid, tid) => linkedStudents(tid).filter((s) => !db.enrollments.some((e) => e.courseId === cid && e.studentId === s.id));
export const courseLessons = (cid) => db.lessons.filter((l) => l.courseId === cid).sort((a, b) => lessonDT(a) - lessonDT(b));
/* занятие теперь для нескольких учеников; studentId — fallback для старых данных */
export const lessonStudentIds = (l) => l.studentIds || (l.studentId ? [l.studentId] : []);
export const lessonStudents = (l) => lessonStudentIds(l).map(userById).filter(Boolean);
export const courseHW = (cid) => db.homeworks.filter((h) => h.courseId === cid).sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
export const hwSubs = (hid) => db.submissions.filter((s) => s.hwId === hid);
export const subFor = (hid, sid) => db.submissions.find((s) => s.hwId === hid && s.studentId === sid);
/* studentIds — набор учеников (выдача нескольким / к уроку); studentId: ""/null=весь курс, "none"=никому (черновик), id=индивидуально */
export const hwTargets = (h) => { if (h.studentIds?.length) return h.studentIds.map(userById).filter(Boolean); if (h.studentId === "none") return []; return h.studentId ? [userById(h.studentId)].filter(Boolean) : enrolled(h.courseId); };
export const nextLesson = (cid, sid) => courseLessons(cid).find((l) => (!sid || lessonStudentIds(l).includes(sid)) && lessonDT(l) > new Date());
export const lessonChain = (l) => l.seriesId ? db.lessons.filter((x) => x.seriesId === l.seriesId).sort((a, b) => a.seriesIdx - b.seriesIdx) : [];

export function versionsOf(sub) {
  return sub.versions?.length ? sub.versions
    : [{ idx: 1, text: sub.text, createdAt: sub.submittedAt, grade: sub.grade, comment: sub.comment, files: (sub.files || []).map((f) => f.name) }];
}
export function hwStatus(h, sid) {
  const sub = subFor(h.id, sid);
  if (sub && sub.grade != null) return { cls: "st-done", txt: `Оценено: ${sub.grade}` };
  if (sub) return { cls: "st-wait", txt: sub.edits > 0 ? "На проверке · изменён" : "На проверке" };
  if (new Date(h.due) < new Date()) return { cls: "st-late", txt: "Просрочено" };
  return { cls: "st-none", txt: "Не сдано" };
}
export function canEditHW(h, sub) {
  if (!sub) return true;
  if (h.allowEdit === "never") return false;
  if (sub.grade == null) return true;
  return h.allowEdit === "always";
}

/* ---- boot: миграция legacy + автовход ---- */
export async function boot() {
  window.db = db;
  window.refresh = refresh;
  const legacy = localStorage.getItem(LEGACY_KEY);
  if (legacy) {
    try {
      const old = JSON.parse(legacy);
      if (old.users?.length) {
        const r = await api("/api/migrate", old).catch(() => null);
        if (r?.migrated) { toast("Данные из браузера перенесены на сервер"); localStorage.removeItem(LEGACY_KEY); }
      } else localStorage.removeItem(LEGACY_KEY);
    } catch (e) { localStorage.removeItem(LEGACY_KEY); }
  }
  if (token) {
    try { await refresh(); go("app"); return; } catch (e) { setToken(null); }
  }
  go("landing");
}
