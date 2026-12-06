import React, { useEffect } from "react";
import { state, me, db, useStore, emit, closeModal, courseById } from "./store.js";
import Landing from "./components/Landing.jsx";
import Auth from "./components/Auth.jsx";
import Topbar from "./components/Topbar.jsx";
import Dash from "./components/Dash.jsx";
import Course from "./components/Course.jsx";
import Calendar from "./components/Calendar.jsx";
import Students from "./components/Students.jsx";
import ModalRoot from "./components/Modal.jsx";
import Toasts from "./components/Toasts.jsx";

export default function App() {
  useStore();

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") { closeModal(); state.bellOpen = false; state.menuOpen = false; emit(); } };
    const onClick = (e) => {
      if (!e.target.closest("[data-action]")) {
        if (state.bellOpen && !e.target.closest(".bellwrap")) { state.bellOpen = false; emit(); }
        if (state.menuOpen && !e.target.closest(".tb-menuwrap")) { state.menuOpen = false; emit(); }
      }
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("click", onClick);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("click", onClick); };
  }, []);

  const screen = state.screen;
  const u = me();
  let content = null;
  if (screen === "auth" || (screen === "app" && !u)) {
    content = <Auth />;
  } else if (screen === "app") {
    let view = state.view;
    if (view === "course") {
      const c = courseById(state.courseId);
      const isTutor = u.role === "tutor" && c?.tutorId === u.id;
      const access = isTutor || db.enrollments.some((e) => e.courseId === state.courseId && e.studentId === u.id);
      if (!c || !access) view = "dash";
    }
    if (view === "students" && u.role !== "tutor") view = "dash";
    content = (
      <>
        <Topbar u={u} />
        <main className="main">
          {view === "course" ? <Course u={u} /> : view === "calendar" ? <Calendar u={u} /> : view === "students" ? <Students u={u} /> : <Dash u={u} />}
        </main>
      </>
    );
  }

  return (
    <>
      <Landing />
      <div id="app" hidden={screen === "landing"}>{content}</div>
      <ModalRoot />
      <Toasts />
    </>
  );
}
