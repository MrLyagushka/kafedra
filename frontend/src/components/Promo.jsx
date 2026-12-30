import React from "react";
import { goAuth, demo } from "../actions.js";
import calendar from "../img/promo-calendar.webp";
import homework from "../img/promo-homework.webp";
import prompt from "../img/promo-prompt.webp";
import notify from "../img/promo-notify.webp";

const STEPS = [
  ["Создайте курс", "Предмет и краткое описание. Кафедра выдаст код приглашения."],
  ["Позовите ученика", "Ученик вводит код в своём кабинете — и курс у него."],
  ["Занимайтесь", "Назначайте уроки, выдавайте задания и проверяйте ответы."],
];
const BLOCKS = [
  ["schedule", "Расписание, которое видно целиком", calendar, "Календарь репетитора с занятиями", [
    "Месяц, неделя, три дня или один день по часам",
    "Серии занятий по дням недели — не нужно назначать каждое",
    "Перенос, отмена и конспект к каждому уроку"]],
  ["homework", "Домашние задания и проверка", homework, "Список домашних заданий курса", [
    "Тесты с вводом ответа или выбором варианта, с автопроверкой",
    "Оценка и комментарий репетитора",
    "Файлы к заданиям и история всех попыток"]],
  ["ai", "Задание с помощью нейросети", prompt, "Форма нового задания с кнопкой промта", [
    "Скопируйте готовый промт в любую нейросеть",
    "Вставьте ответ — форма задания заполнится сама",
    "Проверьте и поправьте перед выдачей"]],
  ["notify", "Ничего не забудется", notify, "Настройки уведомлений и напоминаний", [
    "«Скоро занятие» за 24, 3 или 1 час — как удобно",
    "Новые задания, сдачи и оценки на сайте",
    "Telegram-бот напоминает о дедлайнах домашних заданий"]],
];
const ROLES = [
  ["Репетитору", ["Курсы и ученики в одном месте", "Расписание и серии занятий", "Выдача и проверка заданий", "Счётчик оплаченных занятий"]],
  ["Ученику", ["Только свои занятия в календаре", "Задания с дедлайнами", "Оценки и комментарии", "Напоминания в Telegram"]],
];

export default function Promo() {
  return (
    <div className="promo">
      <section id="p-how">
        <h2>Как это работает</h2>
        <ol className="p-steps">{STEPS.map(([t, d]) => <li key={t}><h3>{t}</h3><p>{d}</p></li>)}</ol>
      </section>
      {BLOCKS.map(([id, title, src, alt, points]) => (
        <section id={"p-" + id} className="p-row" key={id}>
          <div><h2>{title}</h2><ul>{points.map((p) => <li key={p}>{p}</li>)}</ul></div>
          <img src={src} alt={alt} loading="lazy" />
        </section>
      ))}
      <section id="p-parents">
        <h2>Родителям — без отдельного аккаунта</h2>
        <p className="p-lead">Подключите Telegram-бота по коду ученика и выберите режим «Родитель». Бот напишет, когда останется одно оплаченное занятие и когда абонемент закончится.</p>
      </section>
      <section id="p-roles" className="p-roles">
        {ROLES.map(([t, list]) => <div key={t}><h2>{t}</h2><ul>{list.map((p) => <li key={p}>{p}</li>)}</ul></div>)}
      </section>
      <section id="p-try" className="p-try">
        <h2>Посмотрите без регистрации</h2>
        <p className="p-lead">Демо открывается с готовыми курсами, занятиями и заданиями.</p>
        <div className="p-actions">
          <button className="btn btn-ghost" data-action="demo" data-role="tutor" onClick={() => demo("tutor")}>Демо: репетитор</button>
          <button className="btn btn-ghost" data-action="demo" data-role="student" onClick={() => demo("student")}>Демо: ученик</button>
          <button className="btn btn-gold" data-action="go-auth" data-tab="register" onClick={() => goAuth("register")}>Создать аккаунт</button>
        </div>
      </section>
    </div>
  );
}
