import React, { useState } from "react";
import { Ic } from "../icons.jsx";
import { state, useStore, api, refresh, go, toast, me, startSession } from "../store.js";
import { setAuthTab, setAuthRole, demo, goLanding } from "../actions.js";

export default function Auth() {
  useStore();
  const [err, setErr] = useState("");
  const t = state.authTab;

  async function onSubmit(e) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const get = (k) => String(fd.get(k) || "").trim();
    try {
      if (t === "login") {
        const j = await api("/api/login", { email: get("email"), pass: get("pass") });
        startSession(j.token); state.view = "dash"; await refresh(); go("app");
        toast(`Здравствуйте, ${me().name.split(" ")[0]}!`);
      } else {
        const j = await api("/api/register", { name: get("name"), email: get("email"), pass: get("pass"), role: state.authRole });
        startSession(j.token); state.view = "dash"; await refresh(); go("app");
        toast(`Аккаунт создан: ${state.authRole === "tutor" ? "репетитор" : "ученик"}`);
      }
    } catch (e2) { setErr(e2.message); }
  }

  return (
    <div className="authwrap"><div className="authcard">
      <div className="logo"><span className="logo-text"><span className="logo-name"><span className="logo-k">К</span>афедра</span><span className="logo-sub" style={{ display: "block" }}>платформа репетиторов</span></span></div>
      <h1>{t === "login" ? "С возвращением" : "Создайте аккаунт"}</h1>
      <p className="sub">{t === "login" ? "Войдите, чтобы продолжить занятия." : "Репетитор — создавайте курсы и ведите учеников. Ученик — занимайтесь и сдавайте ДЗ."}</p>
      <div className="authtabs">
        <button className={t === "login" ? "on" : ""} data-action="auth-tab" data-tab="login" onClick={() => { setAuthTab("login"); setErr(""); }}>Вход</button>
        <button className={t === "register" ? "on" : ""} data-action="auth-tab" data-tab="register" onClick={() => { setAuthTab("register"); setErr(""); }}>Регистрация</button>
      </div>
      {t === "register" ? (
        <div className="roles">
          <button className={"roleopt" + (state.authRole === "tutor" ? " on" : "")} data-action="auth-role" data-role="tutor" onClick={() => setAuthRole("tutor")}><Ic name="tutor" /><div className="t">Репетитор</div><div className="d">курсы, расписание, проверка ДЗ</div></button>
          <button className={"roleopt" + (state.authRole === "student" ? " on" : "")} data-action="auth-role" data-role="student" onClick={() => setAuthRole("student")}><Ic name="student" /><div className="t">Ученик</div><div className="d">занятия и домашние задания</div></button>
        </div>
      ) : null}
      <form data-form={t} onSubmit={onSubmit}>
        {t === "register" ? (
          <div className="field"><label htmlFor="f-name">Имя и фамилия</label><input id="f-name" name="name" required maxLength={60} placeholder="Анна Соколова" autoComplete="name" /></div>
        ) : null}
        <div className="field"><label htmlFor="f-email">Email</label><input id="f-email" name="email" type="email" required placeholder="you@example.com" autoComplete="email" /></div>
        <div className="field"><label htmlFor="f-pass">Пароль</label><input id="f-pass" name="pass" type="password" required minLength={6} placeholder="Минимум 6 символов" autoComplete={t === "login" ? "current-password" : "new-password"} /></div>
        <div className="formerr" id="auth-err">{err}</div>
        <button className="btn btn-gold" style={{ width: "100%" }} type="submit">{t === "login" ? "Войти" : "Зарегистрироваться"}</button>
      </form>
      <div className="demo-row">
        <button className="btn btn-ghost btn-sm" data-action="demo" data-role="tutor" onClick={() => demo("tutor")}>Демо: репетитор</button>
        <button className="btn btn-ghost btn-sm" data-action="demo" data-role="student" onClick={() => demo("student")}>Демо: ученик</button>
      </div>
      <button className="auth-back" data-action="go-landing" onClick={goLanding}>← Вернуться на главную</button>
    </div></div>
  );
}
