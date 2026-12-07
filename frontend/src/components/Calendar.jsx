import React from "react";
import { Ic } from "../icons.jsx";
import { db, state, useStore, emit, courseById, enrolled, myCourses, lessonStudentIds, lessonStudents } from "../store.js";
import { WD, pad, dstr, fmtDate, fmtDateShort, subjectColor } from "../utils.js";
import { openCalendar, calView, calPrev, calNext, calToday, calCell, openLesson, calSlot } from "../actions.js";

const lessonDT = (l) => new Date(`${l.date}T${l.time}:00`);

function calLessons(u, effCourse, effStudent) {
  let ls = db.lessons.filter((l) => {
    const c = courseById(l.courseId);
    return c && (u.role === "tutor" ? c.tutorId === u.id : lessonStudentIds(l).includes(u.id));
  });
  if (effCourse !== "all") ls = ls.filter((l) => l.courseId === effCourse);
  if (u.role === "tutor" && effStudent !== "all") ls = ls.filter((l) => lessonStudentIds(l).includes(effStudent));
  return ls;
}
function calDays() {
  const a = new Date(state.calAnchor); a.setHours(0, 0, 0, 0);
  if (state.calView === "day") return [a];
  const n = state.calView === "week" ? 7 : 3;
  const start = new Date(a);
  if (state.calView === "week") start.setDate(a.getDate() - ((a.getDay() + 6) % 7));
  return Array.from({ length: n }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d; });
}
function calPeriodLabel() {
  const a = state.calAnchor;
  if (state.calView === "month") {
    const s = a.toLocaleDateString("ru-RU", { month: "long", year: "numeric" });
    return s.charAt(0).toUpperCase() + s.slice(1);
  }
  const days = calDays();
  if (state.calView === "day") return fmtDate(dstr(a));
  return `${fmtDateShort(dstr(days[0]))} — ${fmtDateShort(dstr(days[days.length - 1]))}`;
}

const statusLabel = (st) => st === "cancelled" ? "Отменено" : st === "rescheduled" ? "Перенесено" : null;

function CalChip({ l }) {
  const col = subjectColor(courseById(l.courseId)?.subject);
  return (
    <button className={"cal-chip" + (lessonDT(l) < new Date() ? " past" : "") + (l.status ? " " + l.status : "")} style={{ "--cc": col }} data-action="open-lesson" data-id={l.id} onClick={(e) => { e.stopPropagation(); openLesson(l.id); }}>
      <b>{l.time}</b>{l.status ? <span className="cal-flag">{statusLabel(l.status)}</span> : null}<span className="cc-topic">{l.topic}</span>
    </button>
  );
}

function CalMonth({ ls }) {
  const a = state.calAnchor;
  const start = new Date(a.getFullYear(), a.getMonth(), 1);
  start.setDate(1 - ((start.getDay() + 6) % 7));
  const today = dstr(new Date());
  const cells = [];
  for (let i = 0; i < 42; i++) {
    const d = new Date(start); d.setDate(start.getDate() + i);
    const ds = dstr(d);
    const day = ls.filter((l) => l.date === ds).sort((x, y) => x.time.localeCompare(y.time));
    cells.push(
      <div className={"cal-cell" + (d.getMonth() !== a.getMonth() ? " out" : "") + (ds === today ? " today" : "")} data-action="cal-cell" data-date={ds} key={ds} onClick={() => calCell(ds)}>
        <span className="cal-dnum">{d.getDate()}</span>
        {day.slice(0, 3).map((l) => <CalChip l={l} key={l.id} />)}
        {day.length > 3 ? <span className="cal-more">ещё {day.length - 3}</span> : null}
      </div>
    );
  }
  return <div className="cal-month"><div className="cal-wdrow">{WD.map((w) => <span key={w}>{w}</span>)}</div><div className="cal-grid">{cells}</div></div>;
}

function CalTime({ u, ls, days }) {
  let h0 = 7, h1 = 23;
  ls.forEach((l) => {
    const [hh, mm] = l.time.split(":").map(Number);
    h0 = Math.min(h0, hh);
    h1 = Math.max(h1, Math.ceil((hh * 60 + mm + l.duration) / 60));
  });
  h1 = Math.min(24, h1);
  const hours = Array.from({ length: h1 - h0 }, (_, i) => h0 + i);
  const H = 52, today = dstr(new Date()), now = new Date();
  return (
    <div className="cal-time">
      <div className="cal-trow cal-thead"><span className="cal-gutter"></span>
        {days.map((d) => {
          const ds = dstr(d);
          return <div className={"cal-dhead" + (ds === today ? " today" : "")} data-action="cal-cell" data-date={ds} key={ds} onClick={() => calCell(ds)}><span className="wd">{WD[(d.getDay() + 6) % 7]}</span><span className="dn">{d.getDate()}</span></div>;
        })}
      </div>
      <div className="cal-trow cal-tbody">
        <div className="cal-gutter">{hours.map((h) => <span style={{ top: (h - h0) * H + "px" }} key={h}>{pad(h)}:00</span>)}</div>
        {days.map((d) => {
          const ds = dstr(d);
          const day = ls.filter((l) => l.date === ds).sort((a, b) => lessonDT(a) - lessonDT(b));
          const lanes = [];
          const placed = day.map((l) => {
            const st = lessonDT(l).getTime(), en = st + l.duration * 60000;
            let li = lanes.findIndex((end) => end <= st);
            if (li === -1) { li = lanes.length; lanes.push(en); } else lanes[li] = en;
            return { l, li };
          });
          const n = Math.max(1, lanes.length);
          return (
            <div className="cal-daycol" style={{ height: (h1 - h0) * H + "px" }} key={ds}>
              {u.role === "tutor" ? hours.map((h) => <div className="cal-slot" style={{ top: (h - h0) * H + "px", height: H + "px" }} data-action="cal-slot" data-date={ds} data-time={pad(h) + ":00"} key={h} onClick={() => calSlot(ds, pad(h) + ":00")}></div>) : null}
              {placed.map(({ l, li }) => {
                const [hh, mm] = l.time.split(":").map(Number);
                const top = ((hh * 60 + mm) - h0 * 60) / 60 * H;
                const height = Math.max(26, l.duration / 60 * H - 3);
                const col = subjectColor(courseById(l.courseId)?.subject);
                const who = lessonStudents(l).map((s) => s.name).join(", ");
                return (
                  <button className={"cal-event" + (lessonDT(l) < now ? " past" : "") + (l.status ? " " + l.status : "")} style={{ "--cc": col, top: top + "px", height: height + "px", left: `calc(${li * 100 / n}% + 2px)`, width: `calc(${100 / n}% - 6px)` }} data-action="open-lesson" data-id={l.id} key={l.id} onClick={() => openLesson(l.id)}>
                    <span className="ce-t">{l.time} · {l.duration} мин{l.status ? <> · <span className="cal-flag">{statusLabel(l.status)}</span></> : null}</span><span className="ce-topic">{l.topic}</span><span className="ce-who">{who}</span>
                  </button>
                );
              })}
              {ds === today && now.getHours() >= h0 && now.getHours() < h1 ? <div className="cal-now" style={{ top: ((now.getHours() * 60 + now.getMinutes()) - h0 * 60) / 60 * H + "px" }}></div> : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function Calendar({ u }) {
  useStore();
  const courses = myCourses(u);
  const effCourse = state.calCourse !== "all" && courses.some((c) => c.id === state.calCourse) ? state.calCourse : "all";
  const studs = u.role === "tutor"
    ? [...new Map(courses.filter((c) => effCourse === "all" || c.id === effCourse).flatMap((c) => enrolled(c.id)).map((s) => [s.id, s])).values()]
    : [];
  const effStudent = state.calStudent !== "all" && studs.some((s) => s.id === state.calStudent) ? state.calStudent : "all";
  const ls = calLessons(u, effCourse, effStudent);
  const views = [["month", "Месяц"], ["week", "Неделя"], ["3day", "3 дня"], ["day", "День"]];
  return (
    <>
      <div className="pagehead">
        <div><h1 className="pagetitle">Календарь</h1><p className="sub">{u.role === "tutor" ? "Все занятия ваших курсов. Кликните по свободному часу, чтобы назначить занятие." : "Ваши занятия во всех курсах."}</p></div>
        {u.role === "tutor" ? <button className="btn btn-gold btn-sm" data-action="cal-slot" onClick={() => calSlot(undefined, undefined)}><Ic name="plus" /> Назначить занятие</button> : null}
      </div>
      <div className="cal-controls">
        <div className="cal-seg">{views.map(([v, t]) => <button className={state.calView === v ? "on" : ""} data-action="cal-view" data-v={v} key={v} onClick={() => calView(v)}>{t}</button>)}</div>
        <div className="cal-nav">
          <button className="iconbtn" data-action="cal-prev" aria-label="Назад" onClick={calPrev}><Ic name="back" /></button>
          <button className="btn btn-ghost btn-sm" data-action="cal-today" onClick={calToday}>Сегодня</button>
          <button className="iconbtn" data-action="cal-next" aria-label="Вперёд" style={{ transform: "scaleX(-1)" }} onClick={calNext}><Ic name="back" /></button>
        </div>
        <span className="cal-period">{calPeriodLabel()}</span>
        <span className="spacer"></span>
        <select id="cal-course" className="cal-filter" aria-label="Фильтр по курсу" value={effCourse} onChange={(e) => { state.calCourse = e.target.value; emit(); }}>
          <option value="all">Все курсы</option>
          {courses.map((c) => <option value={c.id} key={c.id}>{c.title}</option>)}
        </select>
        {u.role === "tutor" ? (
          <select id="cal-student" className="cal-filter" aria-label="Фильтр по ученику" value={effStudent} onChange={(e) => { state.calStudent = e.target.value; emit(); }}>
            <option value="all">Все ученики</option>
            {studs.map((s) => <option value={s.id} key={s.id}>{s.name}</option>)}
          </select>
        ) : null}
      </div>
      {state.calView === "month" ? <CalMonth ls={ls} /> : <CalTime u={u} ls={ls} days={calDays()} />}
    </>
  );
}
