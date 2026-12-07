import React from "react";
import { Ic } from "../icons.jsx";
import { db, state, useStore } from "../store.js";
import { relTime, initials } from "../utils.js";
import { dash, openCalendar, openStudents, toggleBell, toggleMenu, readAll, openNotif, enableNotifs, openSettings, logout } from "../actions.js";

function Bell({ u }) {
  const list = db.notifications.filter((n) => n.userId === u.id).slice(0, 30);
  return (
    <div className="bellpanel">
      <div className="bellhead"><span className="t">Уведомления</span>{list.some((n) => !n.read) ? <button data-action="read-all" onClick={readAll}>Прочитать все</button> : null}</div>
      {list.length ? list.map((n) => (
        <div className={"notif" + (n.read ? " read" : "")} data-action="notif" data-id={n.id} role="button" tabIndex={0} key={n.id} onClick={() => openNotif(n.id)}>
          <span className="dot"></span><div><div className="nt">{n.text}</div><div className="nd">{relTime(n.createdAt)}</div></div>
        </div>
      )) : <div className="bellempty">Пока тихо. Здесь появятся новости о курсах, занятиях и ДЗ.</div>}
    </div>
  );
}

export default function Topbar({ u }) {
  useStore();
  const unread = db.notifications.filter((n) => n.userId === u.id && !n.read).length;
  const canNotify = "Notification" in window && Notification.permission === "default";
  return (
    <header className="topbar">
      <button className="logo" data-action="dash" aria-label="На главную" onClick={dash}>
        <span className="logo-text"><span className="logo-name"><span className="logo-k">К</span>афедра</span></span>
      </button>
      <span className="rolechip tb-wide">{u.role === "tutor" ? "репетитор" : "ученик"}</span>
      <button className={"btn tb-wide " + (state.view === "calendar" ? "btn-gold" : "btn-ghost") + " btn-sm"} data-action="calendar" onClick={openCalendar}><Ic name="cal" /> Календарь</button>
      {u.role === "tutor" ? <button className={"btn tb-wide " + (state.view === "students" ? "btn-gold" : "btn-ghost") + " btn-sm"} data-action="students" onClick={openStudents}><Ic name="users" /> Ученики</button> : null}
      <button className={"btn tb-wide " + (state.view === "dash" ? "btn-gold" : "btn-ghost") + " btn-sm"} data-action="dash" onClick={dash}><Ic name="book" /> Курсы</button>
      <span className="spacer"></span>
      {canNotify ? <button className="btn btn-ghost btn-sm tb-wide" data-action="enable-notifs" onClick={enableNotifs}><Ic name="bell" /><span className="uname">Включить уведомления</span></button> : null}
      <div className="bellwrap">
        <button className="iconbtn" data-action="bell" aria-label="Уведомления" onClick={toggleBell}><Ic name="bell" />{unread ? <span className="badge-dot">{unread}</span> : null}</button>
        {state.bellOpen ? <Bell u={u} /> : null}
      </div>
      <div className="userchip"><span className="avatar">{initials(u.name)}</span><span className="uname">{u.name}</span></div>
      <button className="iconbtn tb-wide" data-action="settings" aria-label="Настройки" onClick={openSettings}><Ic name="settings" /></button>
      <button className="iconbtn tb-wide" data-action="logout" aria-label="Выйти" onClick={logout}><Ic name="logout" /></button>
      <div className="tb-menuwrap">
        <button className="iconbtn tb-burger" data-action="menu" aria-label="Меню" aria-expanded={state.menuOpen} onClick={toggleMenu}><Ic name="menu" /></button>
        {state.menuOpen ? (
          <div className="topmenu">
            <div className="tm-head"><span className="avatar">{initials(u.name)}</span><span className="tm-name">{u.name}</span><span className="rolechip">{u.role === "tutor" ? "репетитор" : "ученик"}</span></div>
            <button className={"btn " + (state.view === "calendar" ? "btn-gold" : "btn-ghost") + " btn-sm"} data-action="calendar" onClick={openCalendar}><Ic name="cal" /> Календарь</button>
            {u.role === "tutor" ? <button className={"btn " + (state.view === "students" ? "btn-gold" : "btn-ghost") + " btn-sm"} data-action="students" onClick={openStudents}><Ic name="users" /> Ученики</button> : null}
            <button className={"btn " + (state.view === "dash" ? "btn-gold" : "btn-ghost") + " btn-sm"} data-action="dash" onClick={dash}><Ic name="book" /> Курсы</button>
            {canNotify ? <button className="btn btn-ghost btn-sm" data-action="enable-notifs" onClick={enableNotifs}><Ic name="bell" /> Включить уведомления</button> : null}
            <button className="btn btn-ghost btn-sm" data-action="settings" onClick={openSettings}><Ic name="settings" /> Настройки</button>
            <button className="btn btn-ghost btn-sm" data-action="logout" onClick={logout}><Ic name="logout" /> Выйти</button>
          </div>
        ) : null}
      </div>
    </header>
  );
}
