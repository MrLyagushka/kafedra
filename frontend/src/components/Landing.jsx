import React from "react";
import { Ic, Chevron } from "../icons.jsx";
import { goAuth, openFeature } from "../actions.js";
import { state, useStore } from "../store.js";
import Books from "./Books.jsx";

const NAV = [["courses", "Курсы"], ["schedule", "Расписание"], ["homework", "Проверка ДЗ"], ["notify", "Уведомления"]];
const LINKS = ["Математика", "Физика", "Английский", "История", "Информатика", "Химия", "Литература", "Биология"];

export default function Landing() {
  useStore();
  return (
    <section id="landing" className={state.screen === "landing" ? "" : "gone"} aria-label="Кафедра — платформа для репетиторов">
      <nav className="nav" aria-label="Главная навигация">
        <button className="logo" data-action="go-auth" data-tab="register" aria-label="Кафедра — начать" onClick={() => goAuth("register")}>
          <span className="logo-tile" aria-hidden="true"></span>
          <span><span className="logo-name">Кафедра</span><span className="logo-sub" style={{ display: "block" }}>платформа репетиторов</span></span>
        </button>
        <div className="nav-links">
          {NAV.map(([f, label]) => (
            <button key={f} data-action="feature" data-f={f} onClick={() => openFeature(f)}>{label} <Chevron /></button>
          ))}
        </div>
        <div className="nav-right">
          <button className="nav-signin" data-action="go-auth" data-tab="login" onClick={() => goAuth("login")}>Войти</button>
          <button className="pill" data-action="go-auth" data-tab="register" onClick={() => goAuth("register")}>Создать аккаунт</button>
        </div>
      </nav>

      <h1 className="wordmark">Кафедра</h1>

      <div className="linkrow" aria-hidden="true">
        {LINKS.map((s) => <span key={s}>{s}</span>)}
      </div>

      <Books />

      <div className="hero-feats">
        <span className="hf"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M3 10h18M8 3v4M16 3v4" /></svg> Своё расписание для каждого ученика</span>
        <span className="hf"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v14H4zM8 9h8M8 13h5" /><path d="M15 16l2 2 4-4" /></svg> Проверка ДЗ с оценкой и комментарием</span>
        <span className="hf"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 9a6 6 0 10-12 0c0 6-2 7-2 7h16s-2-1-2-7M10 20a2 2 0 004 0" /></svg> Уведомления прямо в браузере</span>
      </div>
    </section>
  );
}
