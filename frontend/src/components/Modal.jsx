import React, { useState, useRef, useEffect } from "react";
import { Ic } from "../icons.jsx";
import {
  db, state, modal, modalWide, useStore, me, api, refresh, emit, toast, closeModal,
  courseById, userById, enrolled, subFor, hwTargets, lessonChain, versionsOf, addCandidates, linkFor,
  lessonStudentIds, lessonStudents, courseLessons, myCourses, assignHomework, linkHomeworkLesson,
} from "../store.js";
import {
  SUBJECTS, WD_FULL, FEATURES, plural, fmtDate, fmtDateShort, fmtDT, dstr, addDays, initials, answersMatch, readFiles,
} from "../utils.js";
import { featureStart, editLesson, delLesson, setLessonStatus, assignStudent, editCourse, deleteCourse, hwDelete, copyCode, tgRegenCode, tgUnlink, enableNotifs } from "../actions.js";
import { ModalHead, FileChip, FileDown, Empty } from "./common.jsx";
import { HistoryBlock } from "./Course.jsx";

const lessonDT = (l) => new Date(`${l.date}T${l.time}:00`);

/* ----------_FEATURE ---------- */
function FeatureModal({ fkey }) {
  const f = FEATURES[fkey];
  return (
    <>
      <ModalHead title={f.t} sub="" />
      <p style={{ fontSize: 14, lineHeight: 1.7, color: "var(--mut)" }}>{f.d}</p>
      <div className="modal-actions"><button className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Закрыть</button><button className="btn btn-gold" data-action="feature-start" onClick={featureStart}>Создать аккаунт</button></div>
    </>
  );
}

/* ---------- COURSE (create / edit) ---------- */
function CourseModal({ courseId }) {
  const c = courseId ? courseById(courseId) : null;
  async function onSubmit(e) {
    e.preventDefault();
    const get = (k) => String(new FormData(e.currentTarget).get(k) || "").trim();
    if (c) { await editCourse(c.id, { title: get("title"), subject: get("subject"), descr: get("desc") }); return; }
    try {
      const j = await api("/api/courses", { title: get("title"), subject: get("subject"), desc: get("desc") });
      closeModal(); await refresh();
      state.view = "course"; state.courseId = j.courseId; state.tab = "students"; emit();
      toast("Курс создан. Код приглашения: " + j.code);
    } catch (err) { toast(err.message, true); }
  }
  return (
    <>
      <ModalHead title={c ? "Изменить курс" : "Новый курс"} sub={c ? "Название, предмет и описание курса." : "Ученики подключатся к нему по коду приглашения."} />
      <form data-form="course" onSubmit={onSubmit}>
        <div className="field"><label htmlFor="c-title">Название курса</label><input id="c-title" name="title" required maxLength={80} placeholder="Математика ЕГЭ · профиль" defaultValue={c?.title || ""} /></div>
        <div className="field"><label htmlFor="c-subject">Предмет</label><select id="c-subject" name="subject" defaultValue={c?.subject}>{SUBJECTS.map((s) => <option key={s}>{s}</option>)}</select></div>
        <div className="field"><label htmlFor="c-desc">Описание</label><textarea id="c-desc" name="desc" maxLength={400} placeholder="Для кого курс, формат занятий, цели" defaultValue={c?.desc || ""}></textarea></div>
        <div className="modal-actions"><button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button><button className="btn btn-gold" type="submit">{c ? <><Ic name="check" /> Сохранить</> : "Создать курс"}</button></div>
      </form>
    </>
  );
}

/* ---------- COURSE delete ---------- */
function CourseDeleteModal({ courseId }) {
  const c = courseById(courseId);
  if (!c) return null;
  return (
    <>
      <ModalHead title="Удалить курс" sub={`«${c.title}»`} />
      <p style={{ fontSize: 14, lineHeight: 1.7, color: "var(--mut)" }}>Курс исчезнет у вас и у учеников навсегда; данные останутся в базе. Прошедшие занятия продолжат учитываться в остатке оплаченных.</p>
      <div className="modal-actions">
        <button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button>
        <button type="button" className="btn btn-danger" data-action="delete-course" onClick={() => deleteCourse(c.id)}><Ic name="trash" /> Удалить</button>
      </div>
    </>
  );
}

/* ---------- LESSON (new) ---------- */
function LessonModal({ courseId, presetStudent, date, time }) {
  /* courseId = null — из календаря при «Все курсы»: ученики сгруппированы по курсам */
  const groups = (courseId ? [courseById(courseId)] : myCourses(me()))
    .filter(Boolean)
    .map((c) => ({ c, studs: enrolled(c.id) }))
    .filter((g) => g.studs.length);
  const key = (cid, sid) => `${cid}:${sid}`;
  const startWd = ((date ? new Date(date + "T00:00:00") : addDays(1)).getDay() + 6) % 7;
  const [repeat, setRepeat] = useState(false);
  const [wd, setWd] = useState(() => WD_FULL.map((_, i) => ({ on: i === startWd, time: time || "17:00" })));
  const [sel, setSel] = useState(() => {
    if (presetStudent) {
      const own = groups.filter((g) => g.studs.some((s) => s.id === presetStudent));
      return new Set(own.length === 1 ? [key(own[0].c.id, presetStudent)] : []);
    }
    return new Set(groups.length === 1 ? [key(groups[0].c.id, groups[0].studs[0].id)] : []);
  });
  /* занятие принадлежит одному курсу: первая галочка блокирует остальные курсы */
  const picked = groups.find((g) => g.studs.some((s) => sel.has(key(g.c.id, s.id))));
  const timeRef = useRef(null);
  const filesRef = useRef(null);
  const toggleStudent = (id, on) => setSel((prev) => { const next = new Set(prev); on ? next.add(id) : next.delete(id); return next; });

  async function onSubmit(e) {
    e.preventDefault();
    const f = e.currentTarget;
    const get = (k) => String(new FormData(f).get(k) || "").trim();
    const studentIds = picked ? picked.studs.filter((s) => sel.has(key(picked.c.id, s.id))).map((s) => s.id) : [];
    if (!studentIds.length) { toast("Выберите хотя бы одного ученика", true); return; }
    try {
      const files = await readFiles(filesRef.current);
      if (files.length > 5) { toast("Не больше 5 файлов конспекта", true); return; }
      let series = null;
      if (repeat) {
        const weekdays = wd.map((w, i) => ({ weekday: i, time: w.time })).filter((_, i) => wd[i].on);
        if (!weekdays.length) { toast("Выберите хотя бы один день недели", true); return; }
        series = { weekdays, count: parseInt(get("count"), 10) || 4, until: get("until") || null, topics: get("topics").split("\n").map((s) => s.trim()).filter(Boolean) };
      }
      const j = await api("/api/lessons", { courseId: picked.c.id, studentIds, date: get("date"), time: get("time"), duration: get("duration"), topic: get("topic"), series, files });
      closeModal(); await refresh(); toast(j.count > 1 ? `Назначена серия: ${j.count} занятий` : "Занятие назначено");
    } catch (err) { toast(err.message, true); }
  }

  return (
    <>
      <ModalHead title="Назначить занятие" sub="Дата и время — любые, для одного или нескольких учеников." />
      <form data-form="lesson" onSubmit={onSubmit}>
        <div className="field"><label>Ученики — отметьте хотя бы одного</label>
          {groups.map(({ c, studs }) => {
            const off = !!picked && picked.c.id !== c.id;
            return (
              <div key={c.id} data-course={c.id}>
                {!courseId ? <div className="hint" style={{ margin: "8px 0 4px" }}>{c.title}</div> : null}
                <div className="wdpick">{studs.map((s) => (
                  <label className={"wdrow" + (sel.has(key(c.id, s.id)) ? " on" : "") + (off ? " off" : "")} key={s.id}>
                    <input type="checkbox" disabled={off} checked={sel.has(key(c.id, s.id))} onChange={(e) => toggleStudent(key(c.id, s.id), e.target.checked)} />
                    <span>{s.name}</span>
                  </label>
                ))}</div>
              </div>
            );
          })}
          {!courseId && groups.length > 1 ? <div className="hint">Занятие относится к одному курсу. Чтобы выбрать другой курс, снимите все галочки.</div> : null}
        </div>
        <div className="frow">
          <div className="field"><label htmlFor="l-date">Дата</label><input id="l-date" name="date" type="date" required min={dstr(new Date())} defaultValue={date || dstr(addDays(1))} /></div>
          <div className="field"><label htmlFor="l-time">Время</label><input id="l-time" name="time" type="time" required defaultValue={time || "17:00"} ref={timeRef} /></div>
        </div>
        <div className="frow">
          <div className="field"><label htmlFor="l-dur">Длительность</label><select id="l-dur" name="duration" defaultValue="60"><option value="45">45 минут</option><option value="60">60 минут</option><option value="90">90 минут</option><option value="120">120 минут</option></select></div>
          <div className="field"><label htmlFor="l-topic">Тема занятия</label><input id="l-topic" name="topic" required={!repeat} maxLength={100} placeholder="Тригонометрия: уравнения" /></div>
        </div>
        <div className="field" style={{ marginBottom: 8 }}><label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}><input type="checkbox" id="l-repeat" style={{ width: 16, height: 16, accentColor: "var(--gold)" }} checked={repeat} onChange={(e) => setRepeat(e.target.checked)} /> Повторять серией по дням недели</label></div>
        <div id="series-block" hidden={!repeat}>
          <div className="field"><label>Дни недели — в какие будут занятия</label>
            <div className="wdpick">{WD_FULL.map((w, i) => (
              <label className={"wdrow" + (wd[i].on ? " on" : "")} key={i}>
                <input type="checkbox" className="wd-check" data-wd={i} checked={wd[i].on} onChange={(e) => {
                  const on = e.target.checked;
                  setWd((prev) => prev.map((x, j) => j === i ? { on, time: on ? (timeRef.current?.value || "17:00") : x.time } : x));
                }} />
                <span>{w}</span>
                <input type="time" className="wd-time" value={wd[i].time} disabled={!wd[i].on} onChange={(e) => { const v = e.target.value; setWd((prev) => prev.map((x, j) => j === i ? { ...x, time: v } : x)); }} />
              </label>
            ))}</div>
            <div className="hint">Серия начинается с даты выше и идёт по выбранным дням недели. У каждого дня своё время.</div>
          </div>
          <div className="frow">
            <div className="field"><label htmlFor="l-count">Число занятий</label><input id="l-count" name="count" type="number" min={1} max={60} defaultValue={4} /></div>
            <div className="field"><label htmlFor="l-until">Или до даты (необязательно)</label><input id="l-until" name="until" type="date" /></div>
          </div>
          <div className="field"><label htmlFor="l-topics">Чередование тем (по одной в строке, необязательно)</label><textarea id="l-topics" name="topics" style={{ minHeight: 64 }} placeholder={"Теория\nПрактика"}></textarea></div>
          <div className="hint">Темы циклически чередуются из списка по всем занятиям серии.</div>
        </div>
        <div className="field"><label>Конспект (до 5 файлов, 10 МБ каждый)</label><div className="fielddrop"><input id="l-files" type="file" multiple ref={filesRef} /></div><div className="hint">Материалы занятия — увидят все отмеченные ученики.</div></div>
        <div className="modal-actions"><button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button><button className="btn btn-gold" type="submit"><Ic name="cal" /> Назначить</button></div>
      </form>
    </>
  );
}

/* ---------- отметки занятия: «Отменено» / «Перенесено» ---------- */
export const lessonStatusLabel = (st) => st === "cancelled" ? "Отменено" : st === "rescheduled" ? "Перенесено" : null;

function LessonStatusControls({ l }) {
  return (
    <div className="field lesson-status-field">
      <span className="hint">Отметка о занятии — видна ученику в расписании и календаре</span>
      <div className="lesson-status-btns">
        <button type="button" className={"btn btn-sm " + (l.status === "cancelled" ? "btn-danger" : "btn-ghost")} data-action="lesson-status" data-status="cancelled" data-id={l.id} onClick={() => setLessonStatus(l.id, "cancelled")}>Отменено</button>
        <button type="button" className={"btn btn-sm " + (l.status === "rescheduled" ? "btn-blue" : "btn-ghost")} data-action="lesson-status" data-status="rescheduled" data-id={l.id} onClick={() => setLessonStatus(l.id, "rescheduled")}>Перенесено</button>
        {l.status ? <button type="button" className="btn btn-ghost btn-sm" data-action="lesson-status" data-status="" data-id={l.id} onClick={() => setLessonStatus(l.id, null)}>Снять отметку</button> : null}
      </div>
    </div>
  );
}

/* ---------- LESSON view ---------- */
function LessonViewModal({ lessonId }) {
  const l = db.lessons.find((x) => x.id === lessonId);
  if (!l) return null;
  const c = courseById(l.courseId), studs = lessonStudents(l);
  const isTutor = me()?.role === "tutor";
  const past = lessonDT(l) < new Date();
  const chain = lessonChain(l);
  return (
    <>
      <ModalHead title={l.topic} sub={`${c?.title || ""} · ${fmtDate(l.date)}`} />
      <div className="subcard">
        <div className="who"><span className="timechip">{l.time}</span><span className="t">{l.duration} минут</span>
          {past ? <span className="status st-none">прошло</span> : <span className="status st-done">запланировано</span>}
          {l.status ? <span className={"status " + (l.status === "cancelled" ? "st-late" : "st-resched")}>{lessonStatusLabel(l.status)}</span> : null}
          {chain.length ? <span className="status st-wait">серия: {l.seriesIdx + 1} из {chain.length}</span> : null}</div>
        <div className="gmeta" style={{ marginTop: 8 }}>{c?.subject || ""} · {studs.length > 1 ? "ученики" : "ученик"}: {studs.map((s) => s.name).join(", ") || "—"}</div>
      </div>
      {isTutor ? <LessonStatusControls l={l} /> : null}
      <div className="modal-actions">
        {isTutor ? <button className="btn btn-ghost" data-action="edit-lesson" data-id={l.id} onClick={() => editLesson(l.id)}><Ic name="cal" /> Изменить</button> : null}
        {isTutor && !past ? <button className="btn btn-danger" data-action="del-lesson" data-id={l.id} onClick={() => delLesson(l.id)}><Ic name="trash" /> Отменить занятие</button> : null}
        <button className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Закрыть</button>
      </div>
    </>
  );
}

/* ---------- LESSON edit ---------- */
function LessonEditModal({ lessonId }) {
  const l = db.lessons.find((x) => x.id === lessonId);
  const studs = enrolled(l?.courseId);
  const [sel, setSel] = useState(() => new Set(lessonStudentIds(l || {}).filter((id) => studs.some((s) => s.id === id))));
  const filesRef = useRef(null);
  if (!l) return null;
  const toggleStudent = (id, on) => setSel((prev) => { const next = new Set(prev); on ? next.add(id) : next.delete(id); return next; });
  const tail = lessonChain(l).filter((x) => x.seriesIdx >= l.seriesIdx);
  const durs = [45, 60, 90, 120];
  if (!durs.includes(l.duration)) durs.push(l.duration);
  async function onSubmit(e) {
    e.preventDefault();
    /* currentTarget обнуляется после первого await — запоминаем форму сразу */
    const f = e.currentTarget;
    const get = (k) => String(new FormData(f).get(k) || "").trim();
    const studentIds = studs.filter((s) => sel.has(s.id)).map((s) => s.id);
    if (!studentIds.length) { toast("Выберите хотя бы одного ученика", true); return; }
    try {
      const files = await readFiles(filesRef.current);
      if (files.length > 5) { toast("Не больше 5 файлов конспекта", true); return; }
      const j = await api("/api/lessons/edit", { id: get("id"), date: get("date"), time: get("time"), duration: get("duration"), topic: get("topic"), scope: get("scope") || "one", studentIds, files });
      closeModal(); await refresh(); toast(j.count > 1 ? `Изменено занятий в цепочке: ${j.count}` : "Занятие изменено");
    } catch (err) { toast(err.message, true); }
  }
  return (
    <>
      <ModalHead title="Изменить занятие" sub={l.topic} />
      <form data-form="lesson-edit" onSubmit={onSubmit}>
        <input type="hidden" name="id" value={l.id} />
        <div className="field"><label>Ученики — отметьте хотя бы одного</label>
          <div className="wdpick">{studs.map((s) => (
            <label className={"wdrow" + (sel.has(s.id) ? " on" : "")} key={s.id}>
              <input type="checkbox" checked={sel.has(s.id)} onChange={(e) => toggleStudent(s.id, e.target.checked)} />
              <span>{s.name}</span>
            </label>
          ))}</div>
        </div>
        <div className="frow">
          <div className="field"><label htmlFor="le-date">Дата</label><input id="le-date" name="date" type="date" required defaultValue={l.date} /></div>
          <div className="field"><label htmlFor="le-time">Время</label><input id="le-time" name="time" type="time" required defaultValue={l.time} /></div>
        </div>
        <div className="frow">
          <div className="field"><label htmlFor="le-dur">Длительность</label><select id="le-dur" name="duration" defaultValue={l.duration}>{durs.map((d) => <option value={d} key={d}>{d} минут</option>)}</select></div>
          <div className="field"><label htmlFor="le-topic">Тема занятия</label><input id="le-topic" name="topic" required maxLength={100} defaultValue={l.topic} /></div>
        </div>
        {tail.length > 1 ? (
          <div className="field"><label htmlFor="le-scope">Применить изменения к</label>
            <select id="le-scope" name="scope" defaultValue="one"><option value="one">Только этому занятию</option><option value="chain">Всей цепочке с этого занятия ({tail.length} шт.)</option></select>
            <div className="hint">При переносе даты/времени остальные занятия цепочки сдвинутся на столько же; тема и длительность применятся ко всем выбранным.</div>
          </div>
        ) : null}
        {l.files?.length ? <div className="field"><label>Прикреплённый конспект</label><div className="filelist">{l.files.map((f) => <FileDown f={f} key={f.id} />)}</div></div> : null}
        <div className="field"><label>Добавить файлы конспекта (до 5, 10 МБ каждый)</label><div className="fielddrop"><input id="le-files" type="file" multiple ref={filesRef} /></div><div className="hint">Новые файлы добавятся к уже прикреплённым.</div></div>
        <LessonStatusControls l={l} />
        <div className="modal-actions"><button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button><button className="btn btn-gold" type="submit"><Ic name="check" /> Сохранить</button></div>
      </form>
    </>
  );
}

/* ---------- LESSON files (конспект, скачивание) ---------- */
function LessonFilesModal({ lessonId }) {
  const l = db.lessons.find((x) => x.id === lessonId);
  if (!l) return null;
  return (
    <>
      <ModalHead title="Конспект занятия" sub={`${l.topic} · ${fmtDate(l.date)}`} />
      {l.files?.length ? <div className="filelist">{l.files.map((f) => <FileDown f={f} key={f.id} />)}</div> : <Empty icon="file" t="Файлов нет" d="К этому занятию пока не прикреплён конспект." />}
      <div className="modal-actions"><button className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Закрыть</button></div>
    </>
  );
}

/* ---------- HW new (text / test builder) ---------- */
const HW_PROMPT = `Опиши задание здесь и/или вставьте файлы (задания, учебник).

Ты — помощник репетитора. По описанию и файлам выше составь домашнее задание и верни ТОЛЬКО JSON-объект без пояснений и без markdown-обёртки.

Формат JSON:
{
  "title": "Название задания",
  "kind": "text",
  "desc": "Что сделать, какие материалы использовать + как правильно заполнять ответы и в каком формате",
  "questions": [
    { "text": "Вопрос", "qtype": "input", "correct": "Правильный ответ" },
    { "text": "Вопрос", "qtype": "choice", "options": ["Вариант 1", "Вариант 2"], "correct": "Вариант 1" }
  ]
}

Правила (соблюдай точно, иначе сайт не примет JSON):
- title: обязательная строка, до 100 символов.
- kind: "text" (одно текстовое задание) или "test" (тест с вопросами).
- desc: обязательная строка до 2000 символов при любом kind — и "text", и "test".
- В desc объясни ученику, как правильно заполнять ответы и в каком формате: для вопросов с вводом — вид ответа (число, слово или фраза), десятичный разделитель (запятая или точка), писать ли единицы измерения; формат обязан совпадать с correct. Для вопросов с выбором — что нужно отметить один вариант. Автопроверка сравнивает ответ с correct дословно (игнорируются только регистр и лишние пробелы): «5,0» и «5.0», «12 см» и «12» — разные ответы.
- questions: нужен только при kind="test", от 1 до 30 вопросов.
- text вопроса: обязательная строка, до 500 символов.
- qtype="input": ученик вводит ответ; correct — необязательная строка до 500 символов для автопроверки.
- qtype="choice": options — массив из 2–8 строк до 300 символов; correct обязан ТОЧНО совпадать с одним из options (либо укажи correctIndex — номер правильного варианта, начиная с 0).
- Рандомно располагать правильный ответ, не ставить всегда на первое место.
- Не добавляй других полей. Дедлайн, ученики и файлы задаются на сайте вручную.
- Пиши на русском языке, если в задании не указано иное.`;

function parseHwJson(raw) {
  let text = String(raw || "").trim();
  const fence = text.match(/```(?:json)?\s*([\s\S]*?)```/i);
  if (fence) text = fence[1].trim();
  const a = text.indexOf("{"), b = text.lastIndexOf("}");
  if (a < 0 || b <= a) return { errors: ["Не найден JSON-объект: вставьте ответ ИИ целиком, от { до }"] };
  let obj;
  try { obj = JSON.parse(text.slice(a, b + 1)); } catch (e) { return { errors: ["JSON не читается: " + e.message] }; }
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) return { errors: ["Ожидался JSON-объект вида { … }"] };
  const errors = [];
  const str = (v) => typeof v === "string" ? v.trim() : "";
  const title = str(obj.title);
  if (!title) errors.push("Название: обязательное поле (строка title)");
  else if (title.length > 100) errors.push(`Название: ${title.length} символов, максимум 100`);
  const kind = obj.kind === undefined ? "text" : obj.kind;
  if (kind !== "text" && kind !== "test") errors.push('Формат: kind должен быть "text" или "test"');
  const desc = str(obj.desc);
  if (desc.length > 2000) errors.push(`Задание: ${desc.length} символов, максимум 2000`);
  if (!desc) errors.push("Описание: поле desc обязательно — что сделать и как заполнять ответы (в каком формате)");
  const questions = [];
  if (kind === "test") {
    if (!Array.isArray(obj.questions) || !obj.questions.length) errors.push("Вопросы: при формате test нужен массив questions (1–30)");
    else if (obj.questions.length > 30) errors.push(`Вопросы: ${obj.questions.length}, максимум 30`);
    else obj.questions.forEach((q, i) => {
      const at = `Вопрос ${i + 1}: `;
      if (!q || typeof q !== "object" || Array.isArray(q)) { errors.push(at + "ожидался объект"); return; }
      const qt = str(q.text);
      if (!qt) errors.push(at + "нужен текст вопроса (поле text)");
      else if (qt.length > 500) errors.push(at + `текст ${qt.length} символов, максимум 500`);
      const qtype = q.qtype === undefined ? "input" : q.qtype;
      if (qtype !== "input" && qtype !== "choice") { errors.push(at + 'qtype должен быть "input" или "choice"'); return; }
      if (qtype === "input") {
        const correct = str(q.correct);
        if (correct.length > 500) errors.push(at + `правильный ответ ${correct.length} символов, максимум 500`);
        questions.push({ text: qt, qtype, options: [], correct });
        return;
      }
      const opts = Array.isArray(q.options) ? q.options.map(str).filter(Boolean) : [];
      if (opts.length < 2 || opts.length > 8) errors.push(at + `нужно 2–8 вариантов ответа, получено ${opts.length}`);
      if (opts.some((o) => o.length > 300)) errors.push(at + "вариант длиннее 300 символов");
      let correct = str(q.correct);
      if (!correct && Number.isInteger(q.correctIndex)) correct = opts[q.correctIndex] || "";
      if (!opts.includes(correct)) errors.push(at + "правильный ответ (correct) должен точно совпадать с одним из вариантов");
      questions.push({ text: qt, qtype, options: opts, correct });
    });
  }
  return errors.length ? { errors } : { data: { title, kind, desc, questions } };
}

let qKeySeq = 0;
function HwNewModal({ courseId }) {
  const studs = enrolled(courseId);
  const d = addDays(3);
  const [kind, setKind] = useState("text");
  const [forMode, setForMode] = useState("all");
  const [sel, setSel] = useState(() => new Set());
  const toggleStudent = (id, on) => setSel((prev) => { const next = new Set(prev); on ? next.add(id) : next.delete(id); return next; });
  const [qs, setQs] = useState([{ key: ++qKeySeq, qtype: "input", optCount: 2, correctIdx: 0 }]);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteText, setPasteText] = useState("");
  const [pasteErrors, setPasteErrors] = useState([]);
  const qwrapRef = useRef(null);
  const hFilesRef = useRef(null);
  const formRef = useRef(null);

  async function copyPrompt() {
    const prompt = me()?.hwPrompt || HW_PROMPT;
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(prompt);
      else {
        const ta = document.createElement("textarea");
        ta.value = prompt; ta.style.cssText = "position:fixed;opacity:0";
        document.body.appendChild(ta); ta.select();
        const ok = document.execCommand("copy"); ta.remove();
        if (!ok) throw new Error("copy failed");
      }
      toast("Промт скопирован — отдайте его ИИ и вставьте ответ кнопкой «Вставить задание»");
    } catch (e) {
      setPasteOpen(true); setPasteText(prompt); setPasteErrors([]);
      toast("Буфер обмена недоступен — промт показан в поле ниже, скопируйте вручную", true);
    }
  }

  function applyPaste() {
    const res = parseHwJson(pasteText);
    if (res.errors) { setPasteErrors(res.errors); return; }
    const hw = res.data;
    const f = formRef.current;
    f.querySelector("#h-title").value = hw.title;
    f.querySelector("#h-desc").value = hw.desc;
    setKind(hw.kind);
    setQs(hw.questions.length
      ? hw.questions.map((q) => ({ key: ++qKeySeq, qtype: q.qtype, optCount: Math.max(2, q.options.length), correctIdx: Math.max(0, q.options.indexOf(q.correct)), text: q.text, correct: q.correct, options: q.options }))
      : [{ key: ++qKeySeq, qtype: "input", optCount: 2, correctIdx: 0 }]);
    setPasteErrors([]); setPasteOpen(false); setPasteText("");
    toast("Задание заполнено из JSON — проверьте и нажмите «Выдать»");
  }

  const addQuestion = () => {
    if (qs.length >= 30) { toast("Не больше 30 вопросов", true); return; }
    setQs((p) => [...p, { key: ++qKeySeq, qtype: "input", optCount: 2, correctIdx: 0 }]);
  };
  const delQuestion = (key) => {
    if (qs.length <= 1) { toast("Нужен хотя бы один вопрос", true); return; }
    setQs((p) => p.filter((q) => q.key !== key));
  };
  const setQ = (key, patch) => setQs((p) => p.map((q) => q.key === key ? { ...q, ...patch } : q));

  async function onSubmit(e) {
    e.preventDefault();
    const f = e.currentTarget;
    const get = (k) => String(new FormData(f).get(k) || "").trim();
    try {
      const hwKind = kind;
      const questions = [];
      if (hwKind === "test") {
        for (const card of qwrapRef.current.querySelectorAll(".qcard")) {
          const text = card.querySelector(".q-text").value.trim();
          if (!text) continue;
          const qtype = card.querySelector(".q-type").value;
          const qfiles = await readFiles(card.querySelector(".q-files"));
          if (qtype === "choice") {
            const options = [...card.querySelectorAll(".q-opt")].map((i) => i.value.trim()).filter(Boolean);
            const checked = card.querySelector('input[type="radio"]:checked');
            questions.push({ text, qtype, options, correct: checked ? options[+checked.value] || "" : "", files: qfiles });
          } else {
            questions.push({ text, qtype, correct: card.querySelector(".q-correct").value.trim(), files: qfiles });
          }
        }
      }
      if (hwKind === "test" && !questions.length) { toast("Добавьте хотя бы один вопрос", true); return; }
      if (forMode === "some" && !sel.size) { toast("Выберите хотя бы одного ученика", true); return; }
      const target = forMode === "some" ? { studentIds: studs.filter((s) => sel.has(s.id)).map((s) => s.id) }
        : { studentId: forMode === "none" ? "none" : null };
      const files = await readFiles(hFilesRef.current);
      await api("/api/homeworks", { courseId: get("courseId"), title: get("title"), desc: get("desc"), due: get("due"), ...target, kind: hwKind, questions, files, allowEdit: get("allowEdit") });
      closeModal(); await refresh(); toast(hwKind === "test" ? "Тест выдан" : "Задание выдано");
    } catch (err) { toast(err.message, true); }
  }

  return (
    <>
      <ModalHead title="Выдать домашнее задание" sub="Ученики получат уведомление в браузере и в кабинете." />
      <form data-form="hw" onSubmit={onSubmit} ref={formRef}>
        <input type="hidden" name="courseId" value={courseId} />
        <div className="field"><label htmlFor="h-title">Название</label><input id="h-title" name="title" required maxLength={100} placeholder="Вариант №7: задания 1–12" /></div>
        <div className="frow">
          <div className="field"><label htmlFor="h-kind">Формат</label><select id="h-kind" name="kind" value={kind} onChange={(e) => setKind(e.target.value)}><option value="text">Текстовое задание</option><option value="test">Тест с полями ответов</option></select></div>
          <div className="field"><label htmlFor="h-due">Дедлайн</label><input id="h-due" name="due" type="datetime-local" required defaultValue={`${dstr(d)}T20:00`} /></div>
        </div>
        <div className="field"><label htmlFor="h-edit">Изменение ответа учеником</label><select id="h-edit" name="allowEdit" defaultValue="until_grade"><option value="until_grade">Можно изменять до оценки</option><option value="never">Запретить изменение</option><option value="always">Можно изменять всегда (после оценки тоже)</option></select></div>
        <div className="field"><label htmlFor="h-for">Кому</label>
          <select id="h-for" value={forMode} onChange={(e) => setForMode(e.target.value)}>
            <option value="all">Всему курсу</option><option value="none">Никому</option>
            {studs.length ? <option value="some">Выбранным ученикам</option> : null}
          </select>
          {forMode === "some" ? (
            <div className="wdpick" style={{ marginTop: 8 }}>{studs.map((s) => (
              <label className={"wdrow" + (sel.has(s.id) ? " on" : "")} key={s.id}>
                <input type="checkbox" checked={sel.has(s.id)} onChange={(e) => toggleStudent(s.id, e.target.checked)} />
                <span>{s.name}</span>
              </label>
            ))}</div>
          ) : null}
        </div>
        <div className="field" id="desc-field"><label htmlFor="h-desc">{kind === "test" ? "Описание (необязательно)" : "Задание"}</label><textarea id="h-desc" name="desc" maxLength={2000} required={kind === "text"} placeholder={kind === "test" ? "Пояснение к тесту: что сделать, какие материалы использовать" : "Что нужно сделать, какие материалы использовать"}></textarea></div>
        <div className="field" id="qblock" hidden={kind !== "test"}>
          <label>Вопросы — ученик введёт ответ в поле под каждым</label>
          <div id="qwrap" ref={qwrapRef}>
            {qs.map((q, n) => (
              <div className="qcard" data-key={q.key} key={q.key}>
                <div className="qrow"><span className="qnum">{n + 1}</span><input className="q-text" maxLength={500} placeholder="Вопрос" defaultValue={q.text || ""} />
                  <select className="q-type" aria-label="Тип вопроса" value={q.qtype} onChange={(e) => setQ(q.key, { qtype: e.target.value })}><option value="input">Ввод ответа</option><option value="choice">Выбор варианта</option></select>
                  <button type="button" className="xbtn" data-action="del-question" aria-label="Удалить вопрос" onClick={() => delQuestion(q.key)}><Ic name="x" /></button></div>
                <div className="q-input-block" hidden={q.qtype === "choice"}><input className="q-correct" maxLength={500} placeholder="Правильный ответ (необязательно — для автопроверки)" defaultValue={q.correct || ""} /></div>
                <div className="q-choice-block" hidden={q.qtype !== "choice"}>
                  <div className="q-opts">
                    {Array.from({ length: q.optCount }, (_, i) => (
                      <div className="qopt" key={i}>
                        <input type="radio" name={`qc-${q.key}`} value={i} aria-label="Правильный вариант" checked={q.correctIdx === i} onChange={() => setQ(q.key, { correctIdx: i })} />
                        <input className="q-opt" maxLength={300} placeholder="Вариант ответа" defaultValue={q.options?.[i] || ""} />
                        <button type="button" className="xbtn" data-action="del-option" aria-label="Удалить вариант" onClick={() => {
                          if (q.optCount <= 2) { toast("Нужно минимум 2 варианта", true); return; }
                          setQ(q.key, { optCount: q.optCount - 1, correctIdx: Math.min(q.correctIdx, q.optCount - 2) });
                        }}><Ic name="x" /></button>
                      </div>
                    ))}
                  </div>
                  <div><button type="button" className="btn btn-ghost btn-sm" data-action="add-option" onClick={() => {
                    if (q.optCount >= 8) { toast("Не больше 8 вариантов", true); return; }
                    setQ(q.key, { optCount: q.optCount + 1 });
                  }}><Ic name="plus" /> Вариант</button></div>
                  <div className="hint">Отметьте кружком правильный вариант</div>
                </div>
                <div className="qfiles"><div className="fielddrop"><input className="q-files" type="file" multiple aria-label="Файлы к вопросу (до 3)" /></div><div className="hint">Файлы к вопросу (до 3, 10 МБ каждый) — например, картинка условия</div></div>
              </div>
            ))}
          </div>
          <button type="button" className="btn btn-ghost btn-sm" data-action="add-question" onClick={addQuestion}><Ic name="plus" /> Добавить вопрос</button>
        </div>
        <div className="field"><label>Материалы (до 5 файлов, 10 МБ каждый)</label><div className="fielddrop"><input id="h-files" type="file" multiple ref={hFilesRef} /></div></div>
        {pasteOpen ? (
          <div className="field hw-paste">
            <label htmlFor="h-json">JSON от ИИ — проверим поля и заполним форму</label>
            <textarea id="h-json" className="hw-json" value={pasteText} onChange={(e) => setPasteText(e.target.value)} placeholder='{ "title": "…", "kind": "text", "desc": "…" }' />
            {pasteErrors.length ? <ul className="hw-errs">{pasteErrors.map((er, i) => <li key={i}>{er}</li>)}</ul> : null}
            <div className="hw-paste-actions">
              <button type="button" className="btn btn-gold btn-sm" data-action="hw-apply-json" onClick={applyPaste}><Ic name="check" /> Применить</button>
              <button type="button" className="btn btn-ghost btn-sm" data-action="hw-paste-hide" onClick={() => { setPasteOpen(false); setPasteErrors([]); }}>Скрыть</button>
            </div>
          </div>
        ) : null}
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" data-action="hw-copy-prompt" onClick={copyPrompt} style={{ marginRight: "auto" }}><Ic name="copy" /> Скопировать промт</button>
          <button type="button" className="btn btn-ghost" data-action="hw-paste-json" onClick={() => { setPasteOpen((v) => !v); setPasteErrors([]); }}><Ic name="file" /> Вставить задание</button>
          <button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button>
          <button className="btn btn-gold" type="submit"><Ic name="send" /> Выдать</button>
        </div>
      </form>
    </>
  );
}

/* ---------- HW detail (tutor review) ---------- */
function GradeForm({ sub }) {
  async function onSubmit(e) {
    e.preventDefault();
    const get = (k) => String(new FormData(e.currentTarget).get(k) || "").trim();
    try {
      await api("/api/grade", { subId: sub.id, grade: get("grade"), comment: get("comment") });
      await refresh();
      toast("Оценка выставлена");
    } catch (err) { toast(err.message, true); }
  }
  return (
    <form data-form="grade" className="gradeline" onSubmit={onSubmit}>
      <input type="hidden" name="subId" value={sub.id} />
      <div className="field"><label>Оценка</label><select name="grade" defaultValue="5"><option value="5">5 — отлично</option><option value="4">4 — хорошо</option><option value="3">3 — удовл.</option><option value="2">2 — плохо</option></select></div>
      <div className="field" style={{ flex: 2 }}><label>Комментарий</label><input name="comment" maxLength={300} placeholder="Что получилось, что доработать" /></div>
      <button className="btn btn-gold btn-sm" type="submit" style={{ marginBottom: 1 }}><Ic name="check" /> Оценить</button>
    </form>
  );
}

function HwDetailModal({ hwId }) {
  const h = db.homeworks.find((x) => x.id === hwId);
  const descRef = useRef(null);
  const [lessonSel, setLessonSel] = useState(h?.lessonId || "");
  /* чекбоксы получателей: набор hw_students / один ученик / весь курс / черновик */
  const initialRecips = () => h?.studentIds?.length ? h.studentIds
    : h?.studentId === "none" ? []
    : h?.studentId ? [h.studentId]
    : enrolled(h?.courseId).map((s) => s.id);
  const [recips, setRecips] = useState(() => new Set(initialRecips()));
  const recipsKey = [hwId, h?.studentId, (h?.studentIds || []).join(","),
    enrolled(h?.courseId).map((s) => s.id).join(",")].join("|");
  useEffect(() => { setRecips(new Set(initialRecips())); }, [recipsKey]);
  const toggleRecip = (id, on) => setRecips((prev) => { const next = new Set(prev); on ? next.add(id) : next.delete(id); return next; });
  /* авто-рост textarea описания до ~70vh, дальше — скролл */
  const growDesc = () => {
    const ta = descRef.current;
    if (!ta) return;
    const max = Math.round(window.innerHeight * 0.7);
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, max) + "px";
    ta.style.overflowY = ta.scrollHeight > max ? "auto" : "hidden";
  };
  useEffect(() => { growDesc(); }, [hwId]);
  useEffect(() => { setLessonSel(h?.lessonId || ""); }, [hwId, h?.lessonId]);
  if (!h) return null;
  const c = courseById(h.courseId);
  const targets = hwTargets(h);
  const studs = enrolled(h.courseId);
  const lessons = courseLessons(h.courseId);
  const lesson = h.lessonId ? db.lessons.find((l) => l.id === h.lessonId) : null;
  async function saveDesc(e) {
    e.preventDefault();
    const desc = String(new FormData(e.currentTarget).get("desc") || "").trim();
    try {
      await api("/api/homework-desc", { hwId: h.id, desc });
      await refresh(); toast("Описание сохранено");
    } catch (err) { toast(err.message, true); }
  }
  async function saveRecips(e) {
    e.preventDefault();
    const ids = studs.filter((s) => recips.has(s.id)).map((s) => s.id);
    if (!ids.length) { toast("Выберите хотя бы одного ученика", true); return; }
    try {
      await assignHomework(h.id, ids);
      await refresh(); toast("Набор получателей сохранён");
    } catch (err) { toast(err.message, true); }
  }
  async function bindLesson(e) {
    e.preventDefault();
    if (!lessonSel) { toast("Выберите урок", true); return; }
    try {
      await linkHomeworkLesson(h.id, lessonSel);
      await refresh(); toast("ДЗ привязано к уроку");
    } catch (err) { toast(err.message, true); }
  }
  async function unbindLesson() {
    try {
      await linkHomeworkLesson(h.id, null);
      await refresh(); toast("ДЗ отвязано от урока");
    } catch (err) { toast(err.message, true); }
  }
  const body = targets.map((s) => {
    const sub = subFor(h.id, s.id);
    if (!sub) {
      const late = new Date(h.due) < new Date();
      return <div className="subcard" key={s.id}><div className="who"><span className="avatar">{initials(s.name)}</span><span className="t">{s.name}</span><span className={"status " + (late ? "st-late" : "st-none")}>{late ? "Просрочено" : "Не сдано"}</span></div></div>;
    }
    const graded = sub.grade != null;
    let answersHTML, autoLine = "";
    if (h.kind === "test") {
      let ans = {}; try { ans = JSON.parse(sub.text); } catch (e) { /* ignore */ }
      const wc = h.questions.filter((q) => q.correct !== undefined);
      if (wc.length) autoLine = ` · автопроверка ${wc.filter((q) => answersMatch(q.correct, ans[q.id])).length}/${wc.length}`;
      answersHTML = h.questions.map((q, i) => {
        const val = ans[q.id] || "";
        const ok = q.correct !== undefined && val ? answersMatch(q.correct, val) : null;
        const badge = ok === null ? null : <span className={"status " + (ok ? "st-done" : "st-late") + " qbadge"}>{ok ? "верно" : "неверно"}</span>;
        return (
          <div className="qa" key={q.id}><div className="qt">{i + 1}. {q.text}{badge}</div>
            {q.files?.length ? <div className="filelist" style={{ marginBottom: 6 }}>{q.files.map((f) => <FileDown f={f} key={f.id} />)}</div> : null}
            <div className={"qv" + (val ? "" : " empty")}>{val || "нет ответа"}</div>
            {q.correct !== undefined ? <div className="gmeta" style={{ marginTop: 4 }}>Правильный ответ: {q.correct}</div> : null}
          </div>
        );
      });
    } else answersHTML = <div className="answer">{sub.text}</div>;
    return (
      <div className="subcard" key={s.id}>
        <div className="who"><span className="avatar">{initials(s.name)}</span><span className="t">{s.name}</span>
          {graded ? <span className="gradechip">{sub.grade} / 5</span> : <span className="status st-wait">На проверке</span>}
          {sub.edits > 0 ? <span className="status st-wait">изменён {sub.edits} {plural(sub.edits, "раз", "раза", "раз")}</span> : null}</div>
        <div className="gmeta">Сдано {fmtDT(sub.submittedAt)}{autoLine}</div>
        {answersHTML}
        {sub.files?.length ? <div className="filelist" style={{ marginBottom: 12 }}>{sub.files.map((f) => <FileDown f={f} key={f.id} />)}</div> : null}
        <HistoryBlock h={h} sub={sub} />
        {graded ? (sub.comment ? <div className="commentbox">{sub.comment}</div> : <div className="gmeta">Без комментария</div>) : <GradeForm sub={sub} />}
      </div>
    );
  });
  const audience = h.studentIds?.length ? `${h.lessonId ? "урок" : "выбранным"} · ${h.studentIds.length} ${plural(h.studentIds.length, "ученик", "ученика", "учеников")}`
    : h.studentId === "none" ? "никому (черновик)"
    : h.studentId ? "индивидуальное задание" : "весь курс";
  const sub = `${c.title} · дедлайн ${fmtDT(h.due)} · ${audience}${h.kind === "test" ? ` · тест, ${h.questions.length} ${plural(h.questions.length, "вопрос", "вопроса", "вопросов")}` : ""}`;
  return (
    <>
      <ModalHead title={h.title} sub={sub} />
      <form className="subcard" style={{ background: "rgba(0,0,0,.3)" }} onSubmit={saveDesc}>
        <div className="field" style={{ margin: 0 }}>
          <label htmlFor="hd-desc">Описание</label>
          <textarea id="hd-desc" name="desc" ref={descRef} onInput={growDesc} maxLength={2000} defaultValue={h.desc || ""} placeholder="Пояснение к заданию: что сделать, какие материалы использовать" />
          <div><button className="btn btn-ghost btn-sm" type="submit" data-action="hw-save-desc"><Ic name="check" /> Сохранить описание</button></div>
        </div>
      </form>
      {h.files?.length ? <div className="subcard" style={{ background: "rgba(0,0,0,.3)" }}><div className="gmeta">Материалы</div><div className="filelist">{h.files.map((f) => <FileDown f={f} key={f.id} />)}</div></div> : null}
      <div className="subcard" style={{ background: "rgba(0,0,0,.3)" }}>
        <div className="gmeta">Назначение</div>
        <form data-form="hw-assign" onSubmit={saveRecips}>
          <div className="field" style={{ marginBottom: 8 }}><label>Получатели — отметьте учеников курса</label>
            {studs.length ? (
              <div className="wdpick">{studs.map((s) => (
                <label className={"wdrow" + (recips.has(s.id) ? " on" : "")} key={s.id}>
                  <input type="checkbox" checked={recips.has(s.id)} onChange={(e) => toggleRecip(s.id, e.target.checked)} />
                  <span>{s.name}</span>
                </label>
              ))}</div>
            ) : <div className="hint">В курсе пока нет учеников.</div>}
          </div>
          <button className="btn btn-ghost btn-sm" type="submit" data-action="hw-assign"><Ic name="check" /> Сохранить набор</button>
          <div className="hint" style={{ marginTop: 6 }}>Набор заменяется целиком; новые получатели получат уведомление. Сохранение сбрасывает привязку к уроку.</div>
        </form>
        <form className="gradeline" data-form="hw-lesson" onSubmit={bindLesson} style={{ marginTop: 10 }}>
          <div className="field"><label htmlFor="hd-lesson">Урок курса</label>
            <select id="hd-lesson" name="lessonId" value={lessonSel} onChange={(e) => setLessonSel(e.target.value)}>
              <option value="" disabled>Выберите урок</option>
              {lessons.map((l) => <option value={l.id} key={l.id}>{fmtDateShort(l.date)} {l.time} · {l.topic || "без темы"}</option>)}
            </select>
          </div>
          <button className="btn btn-ghost btn-sm" type="submit" data-action="hw-lesson" style={{ marginBottom: 1 }}><Ic name="cal" /> Привязать к уроку</button>
          {h.lessonId ? <button type="button" className="btn btn-ghost btn-sm" data-action="hw-lesson-unlink" onClick={unbindLesson} style={{ marginBottom: 1 }}>Отвязать</button> : null}
        </form>
        {lesson ? <div className="gmeta" style={{ marginTop: 8, marginBottom: 0 }}>Текущий урок: {fmtDT(lessonDT(lesson))}{lesson.topic ? ` · ${lesson.topic}` : ""} — при старте урока ДЗ получат все его ученики.</div> : null}
      </div>
      {targets.length ? body
        : h.studentId === "none" ? <Empty icon="hw" t="ДЗ никому не назначено" d="Это черновик. Отметьте получателей выше или привяжите ДЗ к уроку — ученики получат его при старте урока." />
        : <Empty icon="users" t="В курсе нет учеников" d="Задание увидят все, кто подключится к курсу." />}
      <div className="subcard" style={{ background: "rgba(0,0,0,.3)" }}>
        <button type="button" className="btn btn-danger btn-sm" data-action="hw-delete" data-id={h.id} onClick={() => hwDelete(h.id)}><Ic name="trash" /> Удалить ДЗ</button>
      </div>
      <div className="modal-actions"><button className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Закрыть</button></div>
    </>
  );
}

/* ---------- HW submit (student) ---------- */
function HwSubmitModal({ hwId }) {
  const h = db.homeworks.find((x) => x.id === hwId);
  const u = me();
  const [removed, setRemoved] = useState([]);
  const sFilesRef = useRef(null);
  if (!h || !u) return null;
  const sub = subFor(h.id, u.id);
  const late = new Date(h.due) < new Date();
  let prev = {};
  if (h.kind === "test" && sub) { try { prev = JSON.parse(sub.text); } catch (e) { /* ignore */ } }

  async function onSubmit(e) {
    e.preventDefault();
    const f = e.currentTarget;
    const get = (k) => String(new FormData(f).get(k) || "").trim();
    try {
      let text;
      if (h.kind === "test") {
        const answers = {};
        for (const q of h.questions) {
          const v = q.qtype === "choice"
            ? (f.querySelector(`input[name="ans-${q.id}"]:checked`)?.value || "")
            : (f.querySelector(`input[data-q="${q.id}"]`)?.value || "").trim();
          if (!v) { toast("Ответьте на все вопросы теста", true); return; }
          answers[q.id] = v;
        }
        text = JSON.stringify(answers);
      } else text = get("text");
      const addFiles = await readFiles(sFilesRef.current);
      await api("/api/submissions", { hwId: get("hwId"), text, addFiles, removeFileIds: removed });
      closeModal(); await refresh(); toast("Работа отправлена репетитору");
    } catch (err) { toast(err.message, true); }
  }

  const answersHTML = h.kind === "test"
    ? h.questions.map((q, i) => {
        let badge = null;
        if (sub && q.correct !== undefined) {
          const ok = answersMatch(q.correct, prev[q.id]);
          badge = <span className={"status " + (ok ? "st-done" : "st-late") + " qbadge"}>{ok ? "верно" : "неверно"}</span>;
        }
        const qfiles = q.files?.length ? <div className="filelist" style={{ marginBottom: 8 }}>{q.files.map((f) => <FileDown f={f} key={f.id} />)}</div> : null;
        const field = q.qtype === "choice"
          ? <div className="q-choice-block" style={{ marginTop: 0 }}>{q.options.map((o, j) => (
              <label className="qopt" style={{ cursor: "pointer" }} key={j}><input type="radio" name={`ans-${q.id}`} value={o} required={j === 0} defaultChecked={prev[q.id] === o} /><span style={{ fontSize: 13.5, lineHeight: 1.4 }}>{o}</span></label>
            ))}</div>
          : <input name="ans" data-q={q.id} required maxLength={2000} defaultValue={prev[q.id] || ""} placeholder="Ваш ответ" />;
        return <div className="field" key={q.id}><label>{i + 1}. {q.text}{badge}</label>{qfiles}{field}</div>;
      })
    : <div className="field"><label htmlFor="s-text">Ваш ответ</label><textarea id="s-text" name="text" required maxLength={8000} placeholder="Решение, ответы, ссылка на работу" defaultValue={sub?.text || ""}></textarea></div>;

  const subLine = `Дедлайн ${fmtDT(h.due)}${late ? " · истёк — сдать всё равно можно" : ""}${h.kind === "test" ? " · тест" : ""}`;
  const attachFiles = (sub?.files || []).filter((f) => !removed.includes(f.id));
  return (
    <>
      <ModalHead title={h.title} sub={subLine} />
      {sub?.grade != null ? <div className="notif-banner" style={{ marginBottom: 16 }}><Ic name="clock" /><div className="grow"><div className="t">Работа оценена: {sub.grade}/5</div><div className="d">После изменения ответа оценка сбросится, и работа уйдёт на повторную проверку.</div></div></div> : null}
      {h.desc ? <div className="subcard" style={{ background: "rgba(0,0,0,.3)" }}><div className="gmeta" style={{ marginBottom: 6 }}>Задание</div><div style={{ fontSize: 13.5, lineHeight: 1.6, whiteSpace: "pre-wrap" }}>{h.desc}</div></div> : null}
      {h.files?.length ? <div className="subcard" style={{ background: "rgba(0,0,0,.3)" }}><div className="gmeta">Материалы репетитора</div><div className="filelist">{h.files.map((f) => <FileDown f={f} key={f.id} />)}</div></div> : null}
      <form data-form="submission" onSubmit={onSubmit}>
        <input type="hidden" name="hwId" value={h.id} />
        {answersHTML}
        {sub && versionsOf(sub).length > 1 ? <div className="field"><label>История ответов</label><HistoryBlock h={h} sub={sub} /></div> : null}
        {attachFiles.length ? <div className="field"><label>Прикреплённые файлы</label><div className="filelist" id="attach-list">{attachFiles.map((f) => <FileChip f={f} removable key={f.id} onRemove={() => setRemoved((p) => [...p, f.id])} />)}</div></div> : null}
        <div className="field"><label>Прикрепить файлы (до 5, 10 МБ каждый)</label><div className="fielddrop"><input id="s-files" type="file" multiple ref={sFilesRef} /></div></div>
        <div className="modal-actions"><button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button><button className="btn btn-gold" type="submit"><Ic name="send" /> {sub ? "Обновить ответ" : "Сдать работу"}</button></div>
      </form>
    </>
  );
}

/* ---------- назначение курса привязанному ученику ---------- */
function AddStudentModal({ courseId }) {
  const c = courseById(courseId);
  const candidates = addCandidates(courseId, c?.tutorId);
  async function onSubmit(e) {
    e.preventDefault();
    const sid = String(new FormData(e.currentTarget).get("studentId") || "");
    if (sid) await assignStudent(courseId, sid);
  }
  return (
    <>
      <ModalHead title="Добавить ученика" sub={`Курс «${c?.title || ""}» · выберите из привязанных к вам учеников.`} />
      <form data-form="add-student" onSubmit={onSubmit}>
        <div className="field"><label htmlFor="as-student">Ученик</label>
          <select id="as-student" name="studentId">{candidates.map((s) => <option key={s.id} value={s.id}>{s.name} · {s.email}</option>)}</select>
          <div className="hint">Нет нужного ученика? Отправьте ему свой код репетитора — вкладка «Ученики».</div>
        </div>
        <div className="modal-actions"><button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button><button className="btn btn-gold" type="submit" data-action="assign-student"><Ic name="plus" /> Назначить курс</button></div>
      </form>
    </>
  );
}

/* ---------- оплаченные занятия ученика (репетитор, агрегат по всем курсам) ---------- */
function PaidModal({ studentId }) {
  const s = userById(studentId);
  const link = linkFor(me().id, studentId);
  if (!s || !link) return null;
  async function save(paid) {
    try {
      await api("/api/students/paid", { studentId, paid });
      closeModal(); await refresh();
      toast(paid === null ? "Оплаченные занятия сброшены" : `Оплачено занятий: ${paid}`);
    } catch (err) { toast(err.message, true); }
  }
  async function onSubmit(e) {
    e.preventDefault();
    const raw = String(new FormData(e.currentTarget).get("paid") || "").trim();
    const delta = Number(raw);
    if (raw === "" || !Number.isInteger(delta)) { toast("Укажите целое число, например 5 или -2", true); return; }
    const newPaid = (link.paid ?? 0) + delta;
    if (newPaid < 0) { toast("Оплаченных занятий не может быть отрицательным", true); return; }
    await save(newPaid);
  }
  return (
    <>
      <ModalHead title="Оплаченные занятия" sub={`${s.name} · счётчик по всем вашим курсам`} />
      <form data-form="paid" onSubmit={onSubmit}>
        <div className="hint paid-remaining" style={{ marginBottom: 12 }}>{link.paid == null ? "Оплачено: не задано" : `Оплачено: ${link.paid} · осталось ${link.remaining}`}{link.paid != null && link.remaining <= 0 ? " — оплаченные занятия закончились" : ""}</div>
        <div className="field"><label htmlFor="paid-count">Добавить оплаченные занятия</label>
          <input id="paid-count" name="paid" type="number" step={1} placeholder="Например, 5 или -2" />
          <div className="hint">Положительное число добавляет занятия, отрицательное — списывает. Отменённые и перенесённые занятия не списываются; остаток уменьшается по мере прохождения занятий.</div>
        </div>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button>
          {link.paid != null ? <button type="button" className="btn btn-danger" data-action="reset-paid" onClick={() => save(null)}>Сбросить</button> : null}
          <button className="btn btn-gold" type="submit" data-action="save-paid"><Ic name="check" /> Сохранить</button>
        </div>
      </form>
    </>
  );
}

/* ---------- настройки: личные данные ---------- */
function ProfileModal() {
  const u = me();
  const [pwOpen, setPwOpen] = useState(false);
  const [prompt, setPrompt] = useState(u?.hwPrompt || HW_PROMPT);
  if (!u) return null;
  async function savePrompt(reset) {
    try {
      const r = await api("/api/hw-prompt", { prompt: reset ? "" : prompt });
      setPrompt(r.hwPrompt || HW_PROMPT);
      await refresh();
      toast(reset ? "Промт сброшен к стандартному" : "Промт сохранён");
    } catch (err) { toast(err.message, true); }
  }
  async function onSubmit(e) {
    e.preventDefault();
    const f = e.currentTarget;
    const fd = new FormData(f);
    const get = (k) => String(fd.get(k) || "").trim();
    const raw = (k) => String(fd.get(k) || "");
    const body = { name: get("name"), email: get("email") };
    if (pwOpen) {
      const cur = raw("currentPassword"), nw = raw("newPassword");
      if (cur || nw) {
        if (!nw) { toast("Укажите новый пароль", true); return; }
        body.currentPassword = cur; body.newPassword = nw;
      }
    }
    try {
      await api("/api/profile", body);
      closeModal(); await refresh(); toast("Данные сохранены");
    } catch (err) { toast(err.message, true); }
  }
  return (
    <>
      <ModalHead title="Настройки" sub="Личные данные и пароль. Роль изменить нельзя." />
      <form data-form="profile" onSubmit={onSubmit}>
        <div className="field"><label htmlFor="p-name">Имя</label><input id="p-name" name="name" required maxLength={80} defaultValue={u.name} /></div>
        <div className="field"><label htmlFor="p-email">Email</label><input id="p-email" name="email" type="email" required maxLength={120} defaultValue={u.email} /></div>
        <div className="field"><label htmlFor="p-role">Роль</label><input id="p-role" value={u.role === "tutor" ? "Репетитор" : "Ученик"} readOnly disabled /><div className="hint">Роль фиксируется при регистрации и не меняется.</div></div>
        <button type="button" className="btn btn-ghost btn-sm" data-action="toggle-password" onClick={(e) => {
          if (pwOpen) { const f = e.currentTarget.form; f.querySelector("#p-current").value = ""; f.querySelector("#p-new").value = ""; }
          setPwOpen((v) => !v);
        }}>{pwOpen ? "Скрыть смену пароля" : "Сменить пароль"}</button>
        <div id="pw-block" hidden={!pwOpen} style={{ marginTop: 12 }}>
          <div className="field"><label htmlFor="p-current">Текущий пароль</label><input id="p-current" name="currentPassword" type="password" autoComplete="current-password" /></div>
          <div className="field"><label htmlFor="p-new">Новый пароль</label><input id="p-new" name="newPassword" type="password" minLength={6} autoComplete="new-password" /><div className="hint">Минимум 6 символов. После смены пароля текущая сессия остаётся активной.</div></div>
        </div>
        <div className="modal-actions"><button type="button" className="btn btn-ghost" data-action="close-modal" onClick={closeModal}>Отмена</button><button className="btn btn-gold" type="submit" data-action="save-profile"><Ic name="check" /> Сохранить</button></div>
      </form>
      {u.role === "tutor" ? (
        <div className="tg-block" style={{ marginTop: 18, borderTop: "1px solid var(--line)", paddingTop: 14 }}>
          <div style={{ fontSize: 14.5, fontWeight: 600 }}>Промт для ИИ — домашние задания</div>
          <div className="hint" style={{ margin: "6px 0 10px" }}>Текст кнопки «Скопировать промт» в форме выдачи ДЗ. Отдайте его ИИ вместе с заданием и вставьте ответ кнопкой «Вставить задание». Формат JSON проверяется при вставке — сохраните правила формата в тексте.</div>
          <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} maxLength={20000} rows={12} style={{ width: "100%", fontFamily: "monospace", fontSize: 12.5, lineHeight: 1.5 }} aria-label="Промт для ИИ" />
          <div style={{ display: "flex", gap: 8, marginTop: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-gold btn-sm" data-action="hw-prompt-save" onClick={() => savePrompt(false)}><Ic name="check" /> Сохранить промт</button>
            <button type="button" className="btn btn-ghost btn-sm" data-action="hw-prompt-reset" onClick={() => savePrompt(true)}>Сбросить к стандартному</button>
          </div>
        </div>
      ) : null}
      {u.tgBot ? (
        <div className="tg-block" style={{ marginTop: 18, borderTop: "1px solid var(--line)", paddingTop: 14 }}>
          <div style={{ fontSize: 14.5, fontWeight: 600 }}>Telegram-уведомления</div>
          <div className="hint" style={{ margin: "6px 0 10px" }}>{u.role === "tutor"
            ? "Откройте бота и отправьте ему код — он привяжется к вам. Репетитору приходят уведомления о сдачах ДЗ учениками и об остатке оплаченных занятий (3, 1, 0)."
            : "Откройте бота и отправьте ему код — он привяжется к вам. Режим (родитель / ученик) выбирается кнопками в боте. Родителю приходят уведомления об оплаченных занятиях, ученику — о дедлайнах и несданных ДЗ."}</div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span className="codepill">{u.tgCode}<button type="button" data-action="copy-tg-code" aria-label="Скопировать код" onClick={() => copyCode(u.tgCode)}><Ic name="copy" /></button></span>
            <a className="btn btn-ghost btn-sm" href={`https://t.me/${u.tgBot}?start=${u.tgCode}`} target="_blank" rel="noreferrer" data-action="open-tg-bot">Открыть бота</a>
            <button type="button" className="btn btn-ghost btn-sm" data-action="tg-regen" onClick={tgRegenCode}>Обновить код</button>
          </div>
          {u.tgLinks?.length ? u.tgLinks.map((l) => (
            <div className="row" key={l.id} style={{ marginTop: 8 }}>
              <div className="grow"><div className="t">{l.name}</div>
                <div className="d">{l.mode === "tutor" ? "Репетитор" : l.mode === "parent" ? "Родитель" : l.mode === "student" ? "Ученик" : "Режим не выбран"}</div></div>
              <div className="actions"><button type="button" className="btn btn-danger btn-sm" data-action="tg-unlink" data-id={l.id} onClick={() => tgUnlink(l.id, l.name)}>Отключить</button></div>
            </div>
          )) : <div className="hint" style={{ marginTop: 10 }}>Привязанных чатов пока нет.</div>}
        </div>
      ) : null}
    </>
  );
}

/* ---------- подключение бота (общий блок) ---------- */
function TgBlock({ u }) {
  return (
    <div className="tg-block" style={{ marginTop: 18, borderTop: "1px solid var(--line)", paddingTop: 14 }}>
      <div style={{ fontSize: 14.5, fontWeight: 600 }}>Telegram-уведомления</div>
      <div className="hint" style={{ margin: "6px 0 10px" }}>{u.role === "tutor"
        ? "Откройте бота и отправьте ему код — он привяжется к вам. Репетитору приходят уведомления о сдачах ДЗ учениками и об остатке оплаченных занятий (3, 1, 0)."
        : "Откройте бота и отправьте ему код — он привяжется к вам. Режим (родитель / ученик) выбирается кнопками в боте. Родителю приходят уведомления об оплаченных занятиях, ученику — о дедлайнах и несданных ДЗ."}</div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <span className="codepill">{u.tgCode}<button type="button" data-action="copy-tg-code" aria-label="Скопировать код" onClick={() => copyCode(u.tgCode)}><Ic name="copy" /></button></span>
        <a className="btn btn-ghost btn-sm" href={`https://t.me/${u.tgBot}?start=${u.tgCode}`} target="_blank" rel="noreferrer" data-action="open-tg-bot">Открыть бота</a>
        <button type="button" className="btn btn-ghost btn-sm" data-action="tg-regen" onClick={tgRegenCode}>Обновить код</button>
      </div>
      {u.tgLinks?.length ? u.tgLinks.map((l) => (
        <div className="row" key={l.id} style={{ marginTop: 8 }}>
          <div className="grow"><div className="t">{l.name}</div>
            <div className="d">{l.mode === "tutor" ? "Репетитор" : l.mode === "parent" ? "Родитель" : l.mode === "student" ? "Ученик" : "Режим не выбран"}</div></div>
          <div className="actions"><button type="button" className="btn btn-danger btn-sm" data-action="tg-unlink" data-id={l.id} onClick={() => tgUnlink(l.id, l.name)}>Отключить</button></div>
        </div>
      )) : <div className="hint" style={{ marginTop: 10 }}>Привязанных чатов пока нет.</div>}
    </div>
  );
}

/* ---------- уведомления: браузер и Telegram ---------- */
function NotifModal() {
  const u = me();
  if (!u) return null;
  const perm = "Notification" in window ? Notification.permission : null;
  return (
    <>
      <ModalHead title="Уведомления" sub="Уведомления в браузере и в Telegram." />
      <div style={{ fontSize: 14.5, fontWeight: 600 }}>В браузере</div>
      <div className="hint" style={{ margin: "6px 0 10px" }}>{perm === "granted" ? "Включены — приходят, пока вкладка открыта."
        : perm === "denied" ? "Запрещены в настройках браузера — разрешите их для этого сайта."
        : perm === "default" ? "Выключены."
        : "Этот браузер не поддерживает уведомления."}</div>
      {perm === "default" ? <button type="button" className="btn btn-ghost btn-sm" data-action="enable-notifs" onClick={enableNotifs}><Ic name="bell" /> Включить уведомления</button> : null}
      {u.tgBot ? <TgBlock u={u} /> : null}
    </>
  );
}

/* ---------- root ---------- */
function renderModal() {
  switch (modal.kind) {
    case "feature": return <FeatureModal fkey={modal.key} />;
    case "course": return <CourseModal courseId={modal.courseId} />;
    case "course-delete": return <CourseDeleteModal courseId={modal.courseId} />;
    case "lesson": return <LessonModal courseId={modal.courseId} presetStudent={modal.presetStudent} date={modal.date} time={modal.time} />;
    case "lesson-view": return <LessonViewModal lessonId={modal.lessonId} />;
    case "lesson-edit": return <LessonEditModal lessonId={modal.lessonId} />;
    case "lesson-files": return <LessonFilesModal lessonId={modal.lessonId} />;
    case "hw-new": return <HwNewModal courseId={modal.courseId} />;
    case "hw-detail": return <HwDetailModal hwId={modal.hwId} />;
    case "hw-submit": return <HwSubmitModal hwId={modal.hwId} />;
    case "paid": return <PaidModal studentId={modal.studentId} />;
    case "add-student": return <AddStudentModal courseId={modal.courseId} />;
    case "profile": return <ProfileModal />;
    case "notif-settings": return <NotifModal />;
    default: return null;
  }
}

export default function ModalRoot() {
  useStore();
  const open = modal !== null;
  return (
    <div id="modalroot" role="dialog" aria-modal="true" className={open ? "open" : ""} onClick={(e) => { if (e.target === e.currentTarget) closeModal(); }}>
      {open ? <div className={"modal" + (modalWide ? " wide" : "")}>{renderModal()}</div> : null}
    </div>
  );
}
