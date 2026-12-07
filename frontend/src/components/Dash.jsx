import React from "react";
import { Ic } from "../icons.jsx";
import { db, useStore, api, refresh, toast, courseById, userById, enrolled, myCourses, myTutors, courseHW, subFor, hwTargets, nextLesson } from "../store.js";
import { plural, fmtDateShort, subjectColor } from "../utils.js";
import { newCourse, openCourse, enableNotifs } from "../actions.js";
import { Empty } from "./common.jsx";

function NotifBanner() {
  if (!("Notification" in window) || Notification.permission !== "default") return null;
  return (
    <div className="notif-banner"><Ic name="bell" />
      <div className="grow"><div className="t">Уведомления в браузере выключены</div><div className="d">Разрешите уведомления, чтобы узнавать о новых ДЗ, оценках и занятиях, даже когда вкладка в фоне.</div></div>
      <button className="btn btn-ghost btn-sm" data-action="enable-notifs" onClick={enableNotifs}>Включить</button>
    </div>
  );
}

function CourseCard({ c }) {
  const studs = enrolled(c.id).length;
  const hw = courseHW(c.id).length;
  const nl = nextLesson(c.id);
  const col = subjectColor(c.subject);
  return (
    <button className="card" data-action="open-course" data-id={c.id} onClick={() => openCourse(c.id)}>
      <span className="bar" style={{ background: col }}></span>
      <span className="subject-tag">{c.subject}</span>
      <h3>{c.title}</h3>
      <div className="meta"><span><b>{studs}</b> {plural(studs, "ученик", "ученика", "учеников")}</span><span><b>{hw}</b> ДЗ</span></div>
      <div className="meta">{nl ? <span>Ближайшее: <b>{fmtDateShort(nl.date)}, {nl.time}</b></span> : <span style={{ color: "var(--mut2)" }}>Занятия не назначены</span>}</div>
    </button>
  );
}

function StudentCourseCard({ c, u }) {
  const tutor = userById(c.tutorId);
  const nl = nextLesson(c.id, u.id);
  const hws = courseHW(c.id).filter((h) => hwTargets(h).some((t) => t.id === u.id));
  const todo = hws.filter((h) => !subFor(h.id, u.id)).length;
  const col = subjectColor(c.subject);
  return (
    <button className="card" data-action="open-course" data-id={c.id} onClick={() => openCourse(c.id)}>
      <span className="bar" style={{ background: col }}></span>
      <span className="subject-tag">{c.subject}</span>
      <h3>{c.title}</h3>
      <div className="meta"><span>Репетитор: <b>{tutor?.name || "—"}</b></span></div>
      <div className="meta">{nl ? <span>Ближайшее: <b>{fmtDateShort(nl.date)}, {nl.time}</b></span> : <span style={{ color: "var(--mut2)" }}>Занятия не назначены</span>}
        {todo ? <span style={{ color: "var(--amber)" }}>ДЗ к сдаче: <b>{todo}</b></span> : null}</div>
    </button>
  );
}

function TutorDash({ u }) {
  const courses = myCourses(u);
  const students = new Set(db.enrollments.filter((e) => courses.some((c) => c.id === e.courseId)).map((e) => e.studentId)).size;
  const pending = db.submissions.filter((s) => s.grade == null && courses.some((c) => c.id === db.homeworks.find((h) => h.id === s.hwId)?.courseId)).length;
  return (
    <>
      <div className="pagehead">
        <div><h1 className="serif">Ваши курсы</h1><p className="sub">Создавайте курсы, подключайте учеников по коду, назначайте занятия и проверяйте домашние задания.</p></div>
        <button className="btn btn-gold" data-action="new-course" onClick={newCourse}><Ic name="plus" /> Создать курс</button>
      </div>
      <NotifBanner />
      <div className="stats">
        <div className="stat"><div className="n">{courses.length}</div><div className="l">{plural(courses.length, "курс", "курса", "курсов")}</div></div>
        <div className="stat"><div className="n">{students}</div><div className="l">{plural(students, "ученик", "ученика", "учеников")}</div></div>
        <div className="stat"><div className="n">{pending}</div><div className="l">ДЗ на проверке</div></div>
      </div>
      {courses.length ? (
        <div className="grid">{courses.map((c) => <CourseCard c={c} key={c.id} />)}
          <button className="card card-new" data-action="new-course" onClick={newCourse}><Ic name="plus" /><span>Новый курс</span></button>
        </div>
      ) : (
        <Empty icon="book" t="Пока нет курсов" d="Создайте первый курс — ученики смогут подключиться к нему по коду приглашения.">
          <div style={{ marginTop: 18 }}><button className="btn btn-gold" data-action="new-course" onClick={newCourse}><Ic name="plus" /> Создать курс</button></div>
        </Empty>
      )}
    </>
  );
}

function StudentDash({ u }) {
  const courses = myCourses(u);
  const tutors = myTutors(u);
  const pendingHW = db.homeworks.filter((h) => courses.some((c) => c.id === h.courseId) && hwTargets(h).some((t) => t.id === u.id) && !subFor(h.id, u.id)).length;

  async function onJoin(e) {
    e.preventDefault();
    const f = e.currentTarget;
    const code = String(new FormData(f).get("code") || "").trim();
    try {
      const j = await api("/api/join", { code });
      f.reset(); await refresh();
      if (j.tutorId) toast(`Вы привязаны к репетитору ${userById(j.tutorId)?.name}`);
      else toast(`Вы в курсе «${courseById(j.courseId)?.title}»`);
    } catch (err) { toast(err.message, true); }
  }

  return (
    <>
      <div className="pagehead">
        <div><h1 className="serif">Мои курсы</h1><p className="sub">Подключайтесь к курсам репетитора по коду, следите за расписанием и сдавайте домашние задания.</p></div>
      </div>
      <NotifBanner />
      <div className="joincard">
        <div className="jhead"><div className="jt">Подключиться к репетитору или курсу</div><div className="jd">Код репетитора привяжет вас один раз — курсы он назначит сам. Код курса подключает к одному курсу.</div></div>
        <form data-form="join" style={{ display: "flex", gap: 12, flex: 1, alignItems: "flex-end", flexWrap: "wrap" }} onSubmit={onJoin}>
          <div className="field"><label htmlFor="join-code">Код репетитора или курса</label><input id="join-code" name="code" required maxLength={8} placeholder="Например, MATH24" style={{ textTransform: "uppercase", letterSpacing: ".15em" }} /></div>
          <button className="btn btn-gold" type="submit" style={{ marginBottom: 0 }}>Подключиться</button>
        </form>
      </div>
      {pendingHW ? (
        <div className="stats"><div className="stat"><div className="n">{pendingHW}</div><div className="l">ДЗ ждут ответа</div></div><div className="stat"><div className="n">{courses.length}</div><div className="l">{plural(courses.length, "курс", "курса", "курсов")}</div></div></div>
      ) : null}
      {tutors.length ? (
        <div className="tutor-chips">Ваши репетиторы: {tutors.map((t) => <span className="chip" key={t.id}>{t.name}</span>)}</div>
      ) : null}
      {courses.length ? (
        <div className="grid">{courses.map((c) => <StudentCourseCard c={c} u={u} key={c.id} />)}</div>
      ) : (
        <Empty icon="users" t="Вы пока не подключены к курсам" d="Введите код приглашения выше — и курс появится здесь вместе с расписанием и заданиями." />
      )}
    </>
  );
}

export default function Dash({ u }) {
  useStore();
  return u.role === "tutor" ? <TutorDash u={u} /> : <StudentDash u={u} />;
}
