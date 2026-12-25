import React from "react";
import { Ic } from "../icons.jsx";
import {
  db, state, useStore, openModal, courseById, userById, enrolled, courseLessons, courseHW,
  hwSubs, subFor, hwTargets, nextLesson, versionsOf, hwStatus, canEditHW, histOpen,
  linkedStudents, addCandidates, linkFor, lessonStudentIds, lessonStudents,
} from "../store.js";
import { plural, fmtDate, fmtDateShort, fmtDT, dstr, subjectColor, initials, norm } from "../utils.js";
import { dash, setTab, newLesson, removeStudent, editLesson, delLesson, newHw, openHw, submitHw, copyCode, toggleHistory, openCourseEdit, openCourseDelete, openLessonFiles } from "../actions.js";
import { Empty, FileDown } from "./common.jsx";

/* ---- история попыток (общая для репетитора и ученика) ---- */
export function VersionBlock({ h, v, isLast }) {
  let body;
  if (h.kind === "test") {
    let ans = {}; try { ans = JSON.parse(v.text); } catch (e) { /* ignore */ }
    body = h.questions.map((q, i) => (
      <div className="qa" key={q.id}><div className="qt">{i + 1}. {q.text}</div><div className={"qv" + (ans[q.id] ? "" : " empty")}>{ans[q.id] || "нет ответа"}</div></div>
    ));
  } else body = <div className="answer">{v.text}</div>;
  const badge = v.grade != null ? <span className="gradechip">{v.grade} / 5</span>
    : isLast ? <span className="status st-wait">на проверке</span> : <span className="status st-none">заменена</span>;
  return (
    <div className="subcard" style={{ background: "rgba(0,0,0,.25)" }}>
      <div className="who"><span className="t">Попытка {v.idx}</span>{badge}<span className="gmeta" style={{ marginLeft: "auto" }}>{fmtDT(v.createdAt)}</span></div>
      {v.comment ? <div className="commentbox" style={{ marginBottom: 10 }}>{v.comment}</div> : null}
      {body}
      {v.files?.length ? <div className="gmeta" style={{ marginTop: 8 }}>Файлы: {v.files.join(", ")}</div> : null}
    </div>
  );
}

export function HistoryBlock({ h, sub }) {
  const vers = versionsOf(sub);
  if (vers.length < 2) return null;
  const open = histOpen.has(sub.id);
  return (
    <div style={{ marginTop: 12 }}>
      <button type="button" className="btn btn-ghost btn-sm" data-action="toggle-history" data-id={sub.id} onClick={() => toggleHistory(sub.id)}><Ic name="clock" /> История ответов ({vers.length})</button>
      {open ? <div style={{ marginTop: 10 }}>{vers.map((v, i) => <VersionBlock h={h} v={v} isLast={i === vers.length - 1} key={v.idx} />)}</div> : null}
    </div>
  );
}

/* ---- вкладка «Ученики» ---- */
function StudentsTab({ c }) {
  const studs = enrolled(c.id);
  const candidates = addCandidates(c.id, c.tutorId);
  return (
    <>
      <div className="pagehead" style={{ marginBottom: 18 }}>
        <p className="sub" style={{ margin: 0 }}>Отправьте ученику код <b style={{ color: "var(--gold)", letterSpacing: ".12em" }}>{c.code}</b> — он введёт его в своём кабинете и подключится к курсу.</p>
        <button className="btn btn-gold btn-sm" data-action="add-student" disabled={!candidates.length} onClick={() => openModal("add-student", { courseId: c.id })}><Ic name="plus" /> Добавить ученика</button>
      </div>
      {!candidates.length ? (
        <p className="sub" style={{ marginTop: -8, marginBottom: 18 }}>{linkedStudents(c.tutorId).length ? "Все привязанные ученики уже в курсе." : "Нет привязанных учеников — отправьте свой код репетитора (вкладка «Ученики»)."}</p>
      ) : null}
      {studs.length ? studs.map((s) => {
        const nl = nextLesson(c.id, s.id);
        const en = db.enrollments.find((e) => e.courseId === c.id && e.studentId === s.id);
        return (
          <div className="row" key={s.id}>
            <span className="avatar">{initials(s.name)}</span>
            <div className="grow"><div className="t">{s.name}</div><div className="d">{s.email} · с нами с {fmtDateShort(dstr(new Date(en.joinedAt)))}{nl ? ` · ближайшее занятие: ${fmtDateShort(nl.date)}, ${nl.time}` : ""}</div>
            </div>
            <div className="actions">
              <button className="btn btn-ghost btn-sm" data-action="new-lesson" data-student={s.id} onClick={() => newLesson(s.id)}><Ic name="cal" /> Назначить занятие</button>
              <button className="btn btn-danger btn-sm" data-action="remove-student" data-id={s.id} onClick={() => removeStudent(s.id)}>Отключить</button>
            </div>
          </div>
        );
      }) : <Empty icon="users" t="Учеников пока нет" d="Поделитесь кодом приглашения. Как только ученик подключится, он появится здесь — и вы сможете назначать ему занятия." />}
    </>
  );
}

/* ---- вкладка «Расписание» ---- */
function LessonRow({ c, l, isTutor, past }) {
  const names = lessonStudents(l).map((s) => s.name).join(", ") || "Ученик";
  return (
    <div className={"row" + (l.status ? " " + l.status : "")} style={past ? { opacity: 0.55 } : undefined}>
      <span className="timechip">{l.time}</span>
      <div className="grow"><div className="t">{l.topic}</div><div className="d">{names} · {l.duration} мин</div></div>
      {l.files?.length ? <button className="btn btn-ghost btn-sm" data-action="lesson-files" data-id={l.id} aria-label="Конспект занятия" title="Конспект занятия" onClick={() => openLessonFiles(l.id)}><Ic name="file" /> {l.files.length}</button> : null}
      {l.status ? <span className={"status " + (l.status === "cancelled" ? "st-late" : "st-resched")}>{l.status === "cancelled" ? "Отменено" : "Перенесено"}</span> : null}
      {isTutor ? (
        <div className="actions">
          <button className="btn btn-ghost btn-sm" data-action="edit-lesson" data-id={l.id} onClick={() => editLesson(l.id)}><Ic name="cal" /> Изменить</button>
          {!past ? <button className="btn btn-danger btn-sm" data-action="del-lesson" data-id={l.id} onClick={() => delLesson(l.id)}><Ic name="trash" /></button> : null}
        </div>
      ) : null}
    </div>
  );
}

function DayGroups({ lessons, c, isTutor, past }) {
  const days = {};
  lessons.forEach((l) => { (days[l.date] = days[l.date] || []).push(l); });
  return Object.keys(days).sort().map((d) => (
    <React.Fragment key={d}>
      <div className="daylabel">{fmtDate(d)}</div>
      {days[d].map((l) => <LessonRow c={c} l={l} isTutor={isTutor} past={past} key={l.id} />)}
    </React.Fragment>
  ));
}

function ScheduleTab({ c, u, isTutor }) {
  const studs = enrolled(c.id);
  let lessons = courseLessons(c.id);
  if (!isTutor) lessons = lessons.filter((l) => lessonStudentIds(l).includes(u.id));
  else if (state.schedFilter !== "all") lessons = lessons.filter((l) => lessonStudentIds(l).includes(state.schedFilter));
  const upcoming = lessons.filter((l) => new Date(`${l.date}T${l.time}:00`) >= new Date());
  const past = lessons.filter((l) => new Date(`${l.date}T${l.time}:00`) < new Date()).reverse().slice(0, 8);
  return (
    <>
      <div className="pagehead" style={{ marginBottom: 18 }}>
        <p className="sub" style={{ margin: 0 }}>{isTutor ? "Назначайте занятия каждому ученику на любые даты и время — расписание полностью индивидуальное." : "Здесь только ваши занятия. Репетитор назначает их индивидуально."}</p>
        {isTutor ? (
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <select id="sched-filter" aria-label="Фильтр по ученику" style={{ background: "var(--panel2)", border: "1px solid var(--line2)", color: "var(--txt)", borderRadius: 9, padding: "9px 12px", fontSize: 13 }}
              value={state.schedFilter} onChange={(e) => { state.schedFilter = e.target.value; useStoreEmit(); }}>
              <option value="all">Все ученики</option>
              {studs.map((s) => <option value={s.id} key={s.id}>{s.name}</option>)}
            </select>
            <button className="btn btn-gold btn-sm" data-action="new-lesson" onClick={() => newLesson(null)}><Ic name="plus" /> Назначить занятие</button>
          </div>
        ) : null}
      </div>
      {upcoming.length ? <DayGroups lessons={upcoming} c={c} isTutor={isTutor} /> : <Empty icon="cal" t="Предстоящих занятий нет" d={isTutor ? "Назначьте занятие — выберите ученика, дату, время и тему." : "Репетитор ещё не назначил вам занятия."} />}
      {past.length ? <><div className="daylabel" style={{ color: "var(--mut2)" }}>Прошедшие</div>{past.map((l) => <LessonRow c={c} l={l} isTutor={isTutor} past key={l.id} />)}</> : null}
    </>
  );
}

/* ---- вкладка «Домашние задания» ---- */
function HwRowTutor({ h }) {
  const targets = hwTargets(h);
  const subs = hwSubs(h.id);
  const graded = subs.filter((s) => s.grade != null).length;
  const late = new Date(h.due) < new Date();
  return (
    <div className="row">
      <div className="grow"><div className="t">{h.title}</div>
        <div className="d">
          {h.kind === "test" ? `Тест (${h.questions.length} ${plural(h.questions.length, "вопрос", "вопроса", "вопросов")}) · ` : ""}
          {h.studentIds?.length ? `${h.lessonId ? "Урок" : "Выбранным"}: ${h.studentIds.length} ${plural(h.studentIds.length, "ученик", "ученика", "учеников")}`
            : h.studentId === "none" ? "Никому (черновик)"
            : h.studentId ? `Индивидуально: ${userById(h.studentId)?.name || ""}` : "Весь курс"}
          {" · дедлайн "}{fmtDT(h.due)}
          {late ? <> <span style={{ color: "var(--red)" }}>· истёк</span></> : null}
          {` · сдано ${subs.length}/${targets.length}, проверено ${graded}`}
          {subs.some((s) => s.edits > 0) ? <> · <span style={{ color: "var(--amber)" }}>есть изменённые ответы</span></> : null}
        </div>
      </div>
      <div className="actions"><button className="btn btn-ghost btn-sm" data-action="open-hw" data-id={h.id} onClick={() => openHw(h.id)}><Ic name="hw" /> Открыть{subs.length > graded ? ` (${subs.length - graded})` : ""}</button></div>
    </div>
  );
}

function HwRowStudent({ h, u }) {
  const st = hwStatus(h, u.id);
  const sub = subFor(h.id, u.id);
  return (
    <div className="row">
      <div className="grow"><div className="t">{h.title}</div>
        <div className="d">{h.kind === "test" ? "Тест · " : ""}Дедлайн {fmtDT(h.due)}{sub?.files?.length ? ` · файлов: ${sub.files.length}` : ""}{sub?.grade != null && sub.comment ? ` · комментарий: «${sub.comment}»` : ""}</div>
      </div>
      <span className={"status " + st.cls}>{st.txt}</span>
      <div className="actions">{canEditHW(h, sub) ? <button className={"btn " + (sub ? "btn-ghost" : "btn-gold") + " btn-sm"} data-action="submit-hw" data-id={h.id} onClick={() => submitHw(h.id)}><Ic name="send" /> {sub ? "Изменить ответ" : "Сдать"}</button> : null}</div>
    </div>
  );
}

function HwTab({ c, u, isTutor }) {
  const hws = courseHW(c.id).filter((h) => isTutor || hwTargets(h).some((t) => t.id === u.id));
  return (
    <>
      <div className="pagehead" style={{ marginBottom: 18 }}>
        <p className="sub" style={{ margin: 0 }}>{isTutor ? "Выдайте задание всему курсу или конкретному ученику. Ответы приходят сюда — ставьте оценку и комментарий." : "Сдавайте задания до дедлайна. Оценка и комментарий репетитора появятся здесь."}</p>
        {isTutor ? <button className="btn btn-gold btn-sm" data-action="new-hw" onClick={newHw}><Ic name="plus" /> Выдать ДЗ</button> : null}
      </div>
      {hws.length ? hws.map((h) => isTutor ? <HwRowTutor h={h} key={h.id} /> : <HwRowStudent h={h} u={u} key={h.id} />)
        : <Empty icon="hw" t="Заданий пока нет" d={isTutor ? "Выдайте первое домашнее задание — ученики получат уведомление." : "Репетитор ещё не выдал заданий."} />}
    </>
  );
}

/* остаток оплаченных занятий — ученику в шапке курса (агрегат по связи с репетитором) */
function StudentPaidLine({ c, u }) {
  const link = linkFor(c.tutorId, u.id);
  if (!link || link.paid == null) return null;
  return (
    <p className="sub paid-info" data-paid-for={u.id}>Оплачено: {link.paid} · осталось {link.remaining}{link.remaining <= 0 ? <span style={{ color: "var(--red)" }}> · оплаченные занятия закончились</span> : null}</p>
  );
}

/* мелкий хелпер: emit без импорта цикла */
import { emit as useStoreEmit } from "../store.js";

export default function Course({ u }) {
  useStore();
  const c = courseById(state.courseId);
  const isTutor = u.role === "tutor" && c.tutorId === u.id;
  const tabs = isTutor ? [["students", "Ученики"], ["schedule", "Расписание"], ["hw", "Домашние задания"]] : [["schedule", "Расписание"], ["hw", "Домашние задания"]];
  const tab = tabs.some((t) => t[0] === state.tab) ? state.tab : tabs[0][0];
  const col = subjectColor(c.subject);
  return (
    <>
      <button className="backlink" data-action="dash" onClick={dash}><Ic name="back" /> Все курсы</button>
      <div className="pagehead">
        <div className="cr-head">
          <span className="subject-tag" style={{ borderColor: col + "55", color: col }}>{c.subject}</span>
          <h1 className="serif" style={{ marginTop: 10, display: "flex", alignItems: "center", gap: 10 }}>{c.title}{isTutor ? <button className="iconbtn h1-edit" data-action="edit-course" aria-label="Изменить курс" title="Изменить курс" onClick={() => openCourseEdit(c.id)}><Ic name="edit" /></button> : null}</h1>
          {c.desc ? <p className="sub">{c.desc}</p> : null}
          {!isTutor ? <p className="sub">Репетитор: {userById(c.tutorId)?.name || "—"}</p> : null}
          {!isTutor ? <StudentPaidLine c={c} u={u} /> : null}
        </div>
        {isTutor ? (
          <div className="cr-actions">
            <span className="hint">Код приглашения для учеников</span>
            <span className="codepill">{c.code}<button data-action="copy-code" data-code={c.code} aria-label="Скопировать код" onClick={() => copyCode(c.code)}><Ic name="copy" /></button></span>
            <button className="btn btn-danger btn-sm" data-action="delete-course" onClick={() => openCourseDelete(c.id)}><Ic name="trash" /> Удалить курс</button>
          </div>
        ) : null}
      </div>
      <div className="tabs">{tabs.map((t) => <button className={tab === t[0] ? "on" : ""} data-action="tab" data-tab={t[0]} key={t[0]} onClick={() => setTab(t[0])}>{t[1]}</button>)}</div>
      {tab === "students" ? <StudentsTab c={c} /> : tab === "schedule" ? <ScheduleTab c={c} u={u} isTutor={isTutor} /> : <HwTab c={c} u={u} isTutor={isTutor} />}
    </>
  );
}
