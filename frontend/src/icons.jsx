/* Иконки — те же SVG, что в объекте I в index.html (размеры задаёт CSS). */
import React from "react";

const P = {
  bell: <path d="M18 9a6 6 0 10-12 0c0 6-2 7-2 7h16s-2-1-2-7M10 20a2 2 0 004 0" />,
  plus: <path d="M12 5v14M5 12h14" />,
  back: <path d="M15 5l-7 7 7 7" />,
  copy: <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a2 2 0 012-2h10" /></>,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  cal: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M3 10h18M8 3v4M16 3v4" /></>,
  book: <path d="M4 5a2 2 0 012-2h13v16H6a2 2 0 00-2 2zM4 19a2 2 0 012-2h13" />,
  users: <><circle cx="9" cy="8" r="3.4" /><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6M16 5.4a3.4 3.4 0 010 6.4M18.5 14.6c2 .8 3 2.6 3 5.4" /></>,
  hw: <path d="M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h5" />,
  check: <path d="M4 12.5l5 5L20 6.5" />,
  trash: <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6" />,
  logout: <path d="M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10" />,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3.5 2" /></>,
  send: <path d="M21 3L10.5 13.5M21 3l-7 18-3.5-7.5L3 10z" />,
  file: <path d="M6 3h9l4 4v14H6zM15 3v4h4" />,
  tutor: <path d="M12 4L2 9l10 5 10-5zM6 11.5V17c0 1.5 2.7 3 6 3s6-1.5 6-3v-5.5" />,
  student: <><circle cx="12" cy="7.5" r="3.5" /><path d="M4.5 20.5c0-4.1 3.4-7 7.5-7s7.5 2.9 7.5 7" /></>,
};

export function Ic({ name }) {
  return <svg viewBox="0 0 24 24">{P[name]}</svg>;
}

export const Chevron = () => (
  <svg viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" /></svg>
);
