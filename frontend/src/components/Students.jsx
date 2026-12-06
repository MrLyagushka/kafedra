import React from "react";
import { Ic } from "../icons.jsx";
import { db, useStore, linkedStudents, myCourses, linkFor } from "../store.js";
import { plural, fmtDateShort, dstr, initials } from "../utils.js";
import { copyCode, unlinkStudent, editPaid } from "../actions.js";
import { Empty } from "./common.jsx";

/* Отдельная вкладка репетитора: привязанные ученики (по коду репетитора). */
export default function Students({ u }) {
  useStore();
  const studs = linkedStudents(u.id);
  const myCourseIds = new Set(myCourses(u).map((c) => c.id));
  return (
    <>
      <div className="pagehead">
        <div><h1 className="serif">Ученики</h1><p className="sub">Ученик вводит ваш код в своём кабинете и привязывается к вам. Курсы вы назначаете сами — во вкладке «Ученики» на странице курса.</p></div>
        <div style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "flex-end" }}>
          <span className="hint">Ваш код репетитора</span>
          <span className="codepill">{u.tutorCode}<button data-action="copy-code" data-code={u.tutorCode} aria-label="Скопировать код" onClick={() => copyCode(u.tutorCode)}><Ic name="copy" /></button></span>
        </div>
      </div>
      {studs.length ? studs.map((s) => {
        const link = linkFor(u.id, s.id);
        const n = db.enrollments.filter((e) => e.studentId === s.id && myCourseIds.has(e.courseId)).length;
        return (
          <div className="row" key={s.id}>
            <span className="avatar">{initials(s.name)}</span>
            <div className="grow"><div className="t">{s.name}</div>
              <div className="d">{s.email}{link ? ` · привязан с ${fmtDateShort(dstr(new Date(link.createdAt)))}` : ""} · {n} {plural(n, "курс", "курса", "курсов")}</div>
              <div className="d paid-line" data-paid-for={s.id}>{link?.paid == null ? "Оплачено: не задано" : `Оплачено: ${link.paid} · осталось ${link.remaining}`}{link?.paid != null && link.remaining <= 0 ? <span style={{ color: "var(--red)" }}> · оплаченные занятия закончились</span> : null}</div>
            </div>
            <div className="actions">
              <button className="btn btn-ghost btn-sm" data-action="edit-paid" data-id={s.id} onClick={() => editPaid(s.id)}><Ic name="check" /> Оплаченные</button>
              <button className="btn btn-danger btn-sm" data-action="unlink-student" data-id={s.id} onClick={() => unlinkStudent(s.id)}>Отвязать</button>
            </div>
          </div>
        );
      }) : (
        <Empty icon="users" t="Учеников пока нет" d="Отправьте ученику свой код репетитора — он введёт его в своём кабинете и привяжется к вам." />
      )}
    </>
  );
}
