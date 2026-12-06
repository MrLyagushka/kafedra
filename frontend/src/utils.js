/* Чистые утилиты — перенесены из index.html без изменений поведения. */

export const pad = (n) => String(n).padStart(2, "0");
export const dstr = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const addDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d; };
export const fmtDate = (s) => new Date(s + "T00:00:00").toLocaleDateString("ru-RU", { day: "numeric", month: "long", weekday: "short" });
export const fmtDateShort = (s) => new Date(s + "T00:00:00").toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
export const fmtDT = (s) => new Date(s).toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const lessonDT = (l) => new Date(`${l.date}T${l.time}:00`);
export const initials = (n) => n.trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() || "").join("");
export const fmtSize = (n) => n > 1048576 ? (n / 1048576).toFixed(1) + " МБ" : n > 1024 ? Math.round(n / 1024) + " КБ" : n + " Б";
export const norm = (s) => String(s ?? "").trim().toLowerCase().replace(/\s+/g, " ");

export const relTime = (ts) => {
  const m = Math.floor((Date.now() - ts) / 60000);
  if (m < 1) return "только что";
  if (m < 60) return `${m} мин назад`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} ч назад`;
  return new Date(ts).toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
};

export function plural(n, a, b, c) {
  const m = n % 100;
  if (m >= 11 && m <= 14) return c;
  const k = n % 10;
  return k === 1 ? a : (k >= 2 && k <= 4 ? b : c);
}

export async function readFiles(input) {
  const out = [];
  for (const f of [...(input?.files || [])]) {
    if (f.size > 10 * 1024 * 1024) throw new Error(`Файл «${f.name}» больше 10 МБ`);
    const data = await new Promise((res, rej) => {
      const r = new FileReader();
      r.onload = () => res(String(r.result).split(",")[1]);
      r.onerror = () => rej(new Error("Не удалось прочитать файл"));
      r.readAsDataURL(f);
    });
    out.push({ name: f.name, mime: f.type || "application/octet-stream", data });
  }
  return out;
}

export const SUBJECTS = ["Математика", "Физика", "Химия", "Биология", "Английский язык", "Русский язык", "Литература", "История", "Обществознание", "География", "Информатика", "Экономика", "Подготовка к школе", "Другое"];

export function subjectColor(s) {
  const map = { "Математика": "#8ab4e8", "Физика": "#b8acd3", "Химия": "#5fd3c4", "Биология": "#5fd39a", "Английский язык": "#e88a7d", "Русский язык": "#e8c268", "Литература": "#c9b48f", "История": "#d3a06b", "Обществознание": "#8fd0e8", "География": "#a3c98a", "Информатика": "#9aa8e8", "Экономика": "#e8b48a", "Подготовка к школе": "#e8a3c0", "Другое": "#b8a58a" };
  return map[s] || "#b8a58a";
}

export const WD = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
export const WD_FULL = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"];

export const FEATURES = {
  courses: { t: "Курсы и ученики", d: "Любой репетитор регистрируется и создаёт курсы по своему предмету. Ученики подключаются по коду приглашения — без лишних шагов. Все ученики курса видны в одном списке." },
  schedule: { t: "Индивидуальное расписание", d: "Занятия назначаются каждому ученику отдельно: любые даты, время и длительность. У ученика в кабинете — только его занятия, у репетитора — общая картина с фильтром по ученику." },
  homework: { t: "Проверка домашних заданий", d: "Выдавайте ДЗ всему курсу или конкретному ученику, ставьте дедлайны. Ученик сдаёт ответ текстом, репетитор ставит оценку по пятибалльной шкале и оставляет комментарий." },
  notify: { t: "Уведомления в браузере", d: "Новое ДЗ, сданная работа, оценка, назначенное занятие и напоминание за сутки до урока — всё приходит push-уведомлением браузера и дублируется в центре уведомлений." },
};
