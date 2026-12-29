/* Действия навигации и API-вызовы — перенос switch из index.html.
   Внутриформенные манипуляции (вопросы/варианты/файлы) живут в компонентах модалок. */
import {
  state, db, me, token, api, refresh, go, emit, toast, openModal, closeModal,
  startSession, endSession, courseById, userById, myCourses, enrolled,
  histOpen, deleteHomework,
} from "./store.js";
import { dstr } from "./utils.js";

export const goAuth = (tab) => { state.authTab = tab || "login"; go("auth"); };
export const goLanding = () => go("landing");
export const setAuthTab = (tab) => { state.authTab = tab; emit(); };
export const setAuthRole = (role) => { state.authRole = role; emit(); };
export const openFeature = (key) => openModal("feature", { key });
export const featureStart = () => { closeModal(); state.authTab = "register"; go("auth"); };

export async function demo(role) {
  try {
    const j = await api("/api/demo", { role });
    startSession(j.token);
    state.view = "dash"; state.bellOpen = false; await refresh(); go("app");
    toast(`Демо-вход: ${me().name}`);
  } catch (err) { toast(err.message, true); }
}

export function logout() {
  api("/api/logout", {}).catch(() => {});
  endSession();
  state.view = "dash"; state.bellOpen = false; state.menuOpen = false; go("landing");
}

export function dash() { state.view = "dash"; state.courseId = null; state.bellOpen = false; state.menuOpen = false; emit(); window.scrollTo(0, 0); }
export function openCourse(id) {
  state.view = "course"; state.courseId = id;
  state.tab = me()?.role === "tutor" ? "students" : "schedule";
  state.schedFilter = "all"; state.bellOpen = false; emit(); window.scrollTo(0, 0);
}
export const setTab = (t) => { state.tab = t; emit(); };
export const toggleBell = () => { state.bellOpen = !state.bellOpen; state.menuOpen = false; emit(); };
export const toggleMenu = () => { state.menuOpen = !state.menuOpen; state.bellOpen = false; emit(); };
export async function setReminder(hours, on) {
  const set = new Set(me().remindHours);
  on ? set.add(hours) : set.delete(hours);
  try {
    await api("/api/reminders", { hours: [...set] });
    await refresh();
  } catch (e) { toast(e.message, true); }
}
export const openNotifSettings = () => { state.bellOpen = false; state.menuOpen = false; openModal("notif-settings"); };
export const openSettings = () => { state.bellOpen = false; state.menuOpen = false; openModal("profile"); };

export async function readAll() {
  await api("/api/notifications/read", { all: true }).catch((err) => toast(err.message, true));
  await refresh();
}

export async function openNotif(id) {
  const n = db.notifications.find((x) => x.id === id);
  if (!n) return;
  await api("/api/notifications/read", { id: n.id }).catch(() => {});
  n.read = true; state.bellOpen = false;
  if (n.link?.courseId) {
    state.view = "course"; state.courseId = n.link.courseId; state.tab = n.link.tab || "students"; emit();
    if (n.link.hwId) { const h = db.homeworks.find((x) => x.id === n.link.hwId); if (h) openModal("hw-detail", { hwId: h.id }, true); }
  } else emit();
}

export function enableNotifs() {
  state.menuOpen = false;
  if (!("Notification" in window)) { toast("Браузер не поддерживает уведомления", true); return; }
  Notification.requestPermission().then((p) => {
    if (p === "granted") { toast("Уведомления включены"); try { new Notification("Кафедра", { body: "Уведомления подключены. Будем сообщать о занятиях и ДЗ." }); } catch (err) { /* ignore */ } }
    else toast("Уведомления запрещены в настройках браузера", true);
    emit();
  });
}

export const newCourse = () => openModal("course");
export const openCourseEdit = (id) => { const c = courseById(id); if (c) openModal("course", { courseId: c.id }); };
export const openCourseDelete = (id) => { const c = courseById(id); if (c) openModal("course-delete", { courseId: c.id }); };

export async function editCourse(id, body) {
  try { await api("/api/courses/edit", { id, ...body }); closeModal(); await refresh(); toast("Курс изменён"); }
  catch (err) { toast(err.message, true); }
}

export async function deleteCourse(id) {
  try { await api("/api/courses/delete", { id }); closeModal(); await refresh(); dash(); toast("Курс удалён"); }
  catch (err) { toast(err.message, true); }
}
export function newLesson(studentId) { const c = courseById(state.courseId); if (c) openLessonModal(c, studentId || null); }
export function openLessonModal(c, presetStudent, date, time) {
  if (!enrolled(c.id).length) { toast("Сначала подключите учеников к курсу", true); return; }
  openModal("lesson", { courseId: c.id, presetStudent, date, time });
}
export const editPaid = (studentId) => openModal("paid", { studentId });
export const newHw = () => { const c = courseById(state.courseId); if (c) openModal("hw-new", { courseId: c.id }); };
export const openHw = (id) => { const h = db.homeworks.find((x) => x.id === id); if (h) openModal("hw-detail", { hwId: h.id }, true); };
export const submitHw = (id) => { const h = db.homeworks.find((x) => x.id === id); if (h && me()) openModal("hw-submit", { hwId: h.id }); };

export async function hwDelete(id) {
  const h = db.homeworks.find((x) => x.id === id);
  if (!h || !confirm(`Удалить ДЗ «${h.title}»? Ответы и оценки учеников будут удалены безвозвратно.`)) return;
  try { await deleteHomework(id); closeModal(); await refresh(); toast("ДЗ удалено"); }
  catch (err) { toast(err.message, true); }
}

export function copyCode(code) {
  (navigator.clipboard?.writeText(code) || Promise.reject()).then(() => toast("Код скопирован: " + code)).catch(() => toast("Код: " + code));
}

export async function tgRegenCode() {
  if (!confirm("Обновить код Telegram? Старый код перестанет работать, уже привязанные чаты останутся.")) return;
  try { await api("/api/tg-code-regen", {}); await refresh(); toast("Код Telegram обновлён"); }
  catch (err) { toast(err.message, true); }
}

export async function tgUnlink(linkId, name) {
  if (!confirm(`Отключить чат «${name}»? Уведомления в него приходить не будут.`)) return;
  try { await api("/api/tg-unlink", { linkId }); await refresh(); toast("Чат отключён"); }
  catch (err) { toast(err.message, true); }
}

export async function delLesson(id, silent) {
  try { await api("/api/lessons/" + id + (silent ? "?silent=1" : ""), null, "DELETE"); closeModal(); await refresh(); toast("Занятие отменено"); }
  catch (err) { toast(err.message, true); }
}

export async function setLessonStatus(id, status, silent) {
  try {
    await api("/api/lessons/status", { id, status: status || null, silent: !!silent });
    await refresh();
    toast(status === "cancelled" ? "Занятие отмечено: отменено"
      : status === "rescheduled" ? "Занятие отмечено: перенесено" : "Отметка снята");
  } catch (err) { toast(err.message, true); }
}

export async function removeStudent(id) {
  const c = courseById(state.courseId);
  const s = userById(id);
  if (c && s && confirm(`Отключить ${s.name} от курса «${c.title}»? Его занятия и ответы по курсу будут удалены.`)) {
    try { await api("/api/remove-student", { courseId: c.id, studentId: s.id }); await refresh(); toast("Ученик отключён"); }
    catch (err) { toast(err.message, true); }
  }
}

export async function assignStudent(courseId, studentId) {
  try {
    await api("/api/assign-student", { courseId, studentId });
    closeModal(); await refresh();
    toast(`Ученик добавлен в курс «${courseById(courseId)?.title || ""}»`);
  } catch (err) { toast(err.message, true); }
}

export async function unlinkStudent(studentId) {
  const s = userById(studentId);
  if (s && confirm(`Отвязать ${s.name}? Курсы и занятия сохранятся.`)) {
    try { await api("/api/unlink-student", { studentId }); await refresh(); toast("Ученик отвязан"); }
    catch (err) { toast(err.message, true); }
  }
}

export function toggleHistory(id) {
  histOpen.has(id) ? histOpen.delete(id) : histOpen.add(id);
  emit();
}

export const openCalendar = () => { state.view = "calendar"; state.bellOpen = false; state.menuOpen = false; emit(); window.scrollTo(0, 0); };
export const openStudents = () => { state.view = "students"; state.bellOpen = false; state.menuOpen = false; emit(); window.scrollTo(0, 0); };
export const calView = (v) => { state.calView = v; emit(); };
export function calShift(dir) {
  const d = new Date(state.calAnchor);
  if (state.calView === "month") { d.setDate(1); d.setMonth(d.getMonth() + dir); }
  else d.setDate(d.getDate() + dir * (state.calView === "week" ? 7 : state.calView === "3day" ? 3 : 1));
  state.calAnchor = d; emit();
}
export const calPrev = () => calShift(-1);
export const calNext = () => calShift(1);
export const calToday = () => { state.calAnchor = new Date(); emit(); };
export const calCell = (date) => { state.calView = "day"; state.calAnchor = new Date(date + "T00:00:00"); emit(); };
export const openLesson = (id) => { const l = db.lessons.find((x) => x.id === id); if (l) openModal("lesson-view", { lessonId: l.id }); };
export const editLesson = (id) => { const l = db.lessons.find((x) => x.id === id); if (l) openModal("lesson-edit", { lessonId: l.id }); };
export const openLessonFiles = (id) => { const l = db.lessons.find((x) => x.id === id); if (l) openModal("lesson-files", { lessonId: l.id }); };

export function calSlot(date, time) {
  const u = me();
  if (u?.role !== "tutor") return;
  const courses = myCourses(u);
  if (!courses.length) { toast("Сначала создайте курс", true); return; }
  const preset = state.calStudent !== "all" ? state.calStudent : null;
  const c = state.calCourse !== "all" ? courseById(state.calCourse) : null;
  if (c) { openLessonModal(c, preset, date, time); return; }
  /* «Все курсы»: форма показывает учеников всех курсов, курс определяется выбором */
  if (!courses.some((x) => enrolled(x.id).length)) { toast("Сначала подключите учеников к курсу", true); return; }
  openModal("lesson", { courseId: null, presetStudent: preset, date, time });
}

export async function downloadFile(id, name) {
  try {
    const r = await fetch("/api/files/" + id, { headers: token ? { Authorization: "Bearer " + token } : {} });
    if (!r.ok) throw new Error("Не удалось скачать файл");
    const blob = await r.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name || "file";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (err) { toast(err.message, true); }
}

export { dstr };
