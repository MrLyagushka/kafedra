/* HERO: ряд процедурных 3D-книг с волной от курсора (CSS 3D + пружины).
   Перенос buildBooks / decoSVG / initHeroMotion из index.html. */
import React, { useEffect, useRef } from "react";
import book0 from "../assets/books/0.webp";

// bbox книги в рендере scripts/gen_books.py (2048x3072, opaque alpha>=250):
// img масштабируется так, чтобы силуэт книги совпал с CSS-боксом --bw x --bh
const BOOK0_RENDER = { w: 2048, h: 3072, x: 265, y: 393, bh: 2438 };

const BOOKS = [
  { t: "Математика", s: "Профильный уровень", bg: "#013eb0", fg: "#f4f3ef", deco: "bauhaus" },
  { t: "Физика", s: "Механика и поля", bg: "#000621", fg: "#7fd4ff", deco: "grid" },
  { t: "Химия", s: "Органика и неорганика", bg: "#076368", fg: "#eafaf5", deco: "flask" },
  { t: "Английский", s: "Grammar & Speaking", bg: "#c62420", fg: "#f7f1e6", deco: "letters" },
  { t: "История", s: "От Руси до империи", bg: "#7f7263", fg: "#f2ecde", deco: "column" },
  { t: "Информатика", s: "Алгоритмы и код", bg: "#0c0b0b", fg: "#5fd39a", deco: "binary" },
  { t: "Литература", s: "Золотой век", bg: "#170402", fg: "#e8c268", deco: "quote" },
  { t: "Биология", s: "Клетка и организм", bg: "#0a291c", fg: "#cfe8c9", deco: "leaf" },
  { t: "География", s: "Материки и океаны", bg: "#021f42", fg: "#e8d9a8", deco: "globe" },
  { t: "Обществознание", s: "Право и экономика", bg: "#494e68", fg: "#f2f1ed", deco: "scales" },
  { t: "Русский язык", s: "Орфография и пунктуация", bg: "#f4f3ef", fg: "#16120d", deco: "swiss" },
  { t: "Экономика", s: "Спрос и предложение", bg: "#ae4716", fg: "#fbe9d2", deco: "chart" },
  { t: "Геометрия", s: "Планиметрия", bg: "#195433", fg: "#e9f2e4", deco: "compass" },
  { t: "Астрономия", s: "Звёзды и галактики", bg: "#09150b", fg: "#b8acd3", deco: "moon" },
  { t: "Французский", s: "Le français", bg: "#b8acd3", fg: "#1d1630", deco: "letters" },
  { t: "Подготовка к школе", s: "Первые шаги", bg: "#f7d547", fg: "#16120d", deco: "sun" },
];

function decoSVG(kind, fg) {
  const o = `opacity=".5"`;
  const svgs = {
    bauhaus: `<circle cx="70" cy="120" r="46" fill="${fg}" ${o}/><path d="M18 200a44 44 0 0188 0z" fill="${fg}" opacity=".32"/><rect x="20" y="60" width="34" height="34" fill="${fg}" opacity=".28"/>`,
    grid: `<g stroke="${fg}" stroke-width=".7" opacity=".4">${Array.from({ length: 9 }, (_, i) => `<line x1="0" y1="${40 + i * 24}" x2="140" y2="${40 + i * 24}"/>`).join("")}${Array.from({ length: 6 }, (_, i) => `<line x1="${10 + i * 24}" y1="40" x2="${10 + i * 24}" y2="232"/>`).join("")}</g><circle cx="82" cy="136" r="26" fill="none" stroke="${fg}" stroke-width="1.6" opacity=".9"/>`,
    flask: `<path d="M58 70h24M62 70v40l-24 66a10 10 0 009 14h46a10 10 0 009-14l-24-66V70" fill="none" stroke="${fg}" stroke-width="2" opacity=".75"/><circle cx="62" cy="168" r="5" fill="${fg}" opacity=".6"/><circle cx="80" cy="178" r="3.6" fill="${fg}" opacity=".6"/>`,
    letters: `<text x="20" y="150" font-family="Georgia,serif" font-size="88" fill="${fg}" opacity=".55">Aa</text><text x="76" y="205" font-family="Georgia,serif" font-size="44" fill="${fg}" opacity=".35">Bb</text>`,
    column: `<g stroke="${fg}" stroke-width="2" opacity=".65" fill="none"><path d="M40 80h60M44 92h52M48 92v90M62 92v90M78 92v90M92 92v90M40 182h60M34 194h72"/></g>`,
    binary: `<g font-family="monospace" font-size="13" fill="${fg}" opacity=".5"><text x="18" y="80">01001 10110</text><text x="18" y="104">11010 00101</text><text x="18" y="128">00111 01001</text><text x="18" y="152">10010 11100</text><text x="18" y="176">01101 00011</text></g>`,
    quote: `<text x="16" y="165" font-family="Georgia,serif" font-size="150" fill="${fg}" opacity=".5">«</text><text x="62" y="215" font-family="Georgia,serif" font-size="150" fill="${fg}" opacity=".3">»</text>`,
    leaf: `<path d="M70 60c34 26 34 84 0 122-34-38-34-96 0-122z" fill="none" stroke="${fg}" stroke-width="2" opacity=".7"/><path d="M70 70v104M70 96l18-14M70 120l-18-14M70 144l18-14" stroke="${fg}" stroke-width="1.4" opacity=".55" fill="none"/>`,
    globe: `<circle cx="70" cy="130" r="48" fill="none" stroke="${fg}" stroke-width="1.8" opacity=".7"/><ellipse cx="70" cy="130" rx="22" ry="48" fill="none" stroke="${fg}" stroke-width="1.2" opacity=".5"/><path d="M24 114h92M24 146h92" stroke="${fg}" stroke-width="1.2" opacity=".5"/>`,
    scales: `<g stroke="${fg}" stroke-width="2" fill="none" opacity=".7"><path d="M70 70v100M40 170h60M30 92h80M30 92l-14 34a16 16 0 0032 0zM110 92l-14 34a16 16 0 0032 0z"/></g>`,
    swiss: `<g fill="${fg}" opacity=".8"><rect x="20" y="70" width="10" height="110"/><rect x="38" y="70" width="10" height="110" opacity=".55"/><rect x="56" y="70" width="10" height="110" opacity=".3"/><circle cx="102" cy="96" r="18"/></g>`,
    chart: `<g stroke="${fg}" stroke-width="2" fill="none" opacity=".75"><path d="M24 180V70M24 180h96"/><path d="M34 160l24-30 20 14 34-52" stroke-width="2.4"/></g><circle cx="112" cy="92" r="4.5" fill="${fg}" opacity=".85"/>`,
    compass: `<circle cx="70" cy="128" r="46" fill="none" stroke="${fg}" stroke-width="1.8" opacity=".7"/><path d="M70 82v92M24 128h92" stroke="${fg}" stroke-width="1" opacity=".4"/><path d="M70 128l30-30" stroke="${fg}" stroke-width="2.2" opacity=".85"/>`,
    moon: `<g fill="${fg}" opacity=".75"><circle cx="34" cy="120" r="12"/><circle cx="70" cy="120" r="12" opacity=".55"/><circle cx="106" cy="120" r="12" opacity=".3"/></g><path d="M22 160h96" stroke="${fg}" stroke-width="1" opacity=".4"/>`,
    sun: `<circle cx="70" cy="128" r="30" fill="${fg}" opacity=".55"/><g stroke="${fg}" stroke-width="2.4" opacity=".6">${Array.from({ length: 8 }, (_, i) => { const a = i * Math.PI / 4; return `<line x1="${70 + Math.cos(a) * 40}" y1="${128 + Math.sin(a) * 40}" x2="${70 + Math.cos(a) * 52}" y2="${128 + Math.sin(a) * 52}"/>`; }).join("")}</g>`,
  };
  return `<svg viewBox="0 0 140 240" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${svgs[kind] || ""}</svg>`;
}

function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16);
  const r = Math.round(((n >> 16) & 255) * k), g = Math.round(((n >> 8) & 255) * k), b = Math.round((n & 255) * k);
  return `rgb(${r},${g},${b})`;
}

// целые px вместо calc(vw/vh); measure() пересчитывает на resize
const bookXY = (i) => [
  Math.round(window.innerWidth * (0.84 - i * 0.06)),
  Math.round(window.innerHeight * (0.63 - i * 0.0105)),
];

export default function Books() {
  const wrapRef = useRef(null);

  useEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const rises = [...wrap.querySelectorAll(".brise")];
    const wrappers = [...wrap.querySelectorAll(".bookw")];
    const N = rises.length;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const coarse = matchMedia("(pointer: coarse)").matches;
    let centers = [];
    function measure() {
      // целые (чётные) px: половины граней translateZ(±d/2) и 2x-враппер ложатся в пиксельную сетку
      const bw = Math.floor(Math.min(185, Math.max(88, window.innerWidth * 0.12)) / 2) * 2;
      const bh = Math.round((bw * 1.5) / 2) * 2;
      const d = Math.round((bw * 0.16) / 2) * 2;
      const s = document.documentElement.style;
      s.setProperty("--bw", `${bw}px`);
      s.setProperty("--bh", `${bh}px`);
      s.setProperty("--d", `${d}px`);
      s.setProperty("--bw2", "var(--bw)");
      s.setProperty("--bh2", "var(--bh)");
      s.setProperty("--d2", "var(--d)");
      s.setProperty("--cw2", `${2 * bw}px`); // 2x ширина для шрифтов обложки (cover2x scale .5)
      const r = BOOK0_RENDER, ih = Math.round((bh * r.h) / r.bh);
      wrappers.forEach((w, i) => {
        const [x, y0] = bookXY(i); w.style.left = `${x}px`; w.style.top = `${y0}px`;
        const im = w.querySelector(".bimg");
        if (im) {
          im.style.height = `${ih}px`;
          im.style.width = `${Math.round((ih * r.w) / r.h)}px`;
          im.style.left = `${-Math.round((bh * r.x) / r.bh)}px`;
          im.style.top = `${-Math.round((bh * r.y) / r.bh)}px`;
        }
      });
      centers = wrappers.map((w) => { const r = w.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
    }
    measure();
    window.addEventListener("resize", measure);
    if (reduced) { rises.forEach((r) => { r.style.transform = "none"; }); return () => window.removeEventListener("resize", measure); }

    const y = new Float64Array(N).fill(window.innerHeight * 0.7);
    const v = new Float64Array(N);
    const lift = new Float64Array(N);
    const lv = new Float64Array(N);
    const rest = new Int16Array(N); // кадры покоя подряд
    const wc = new Uint8Array(N); // will-change сейчас выставлен
    const lastTy = new Int32Array(N).fill(0x7fffffff);
    let mx = -9999, my = -9999, lastMove = -9999;
    const onMove = (e) => { mx = e.clientX; my = e.clientY; lastMove = performance.now(); };
    const onLeave = () => { mx = my = -9999; };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerleave", onLeave);
    window.addEventListener("blur", onLeave);

    const K = 70, C = 12.5, t0 = performance.now();
    let prev = t0, raf = 0;
    function frame(now) {
      raf = requestAnimationFrame(frame);
      const landing = document.getElementById("landing");
      if (landing && landing.classList.contains("gone")) { prev = now; return; }
      const dt = Math.min((now - prev) / 1000, 0.05); prev = now;
      const t = (now - t0) / 1000;
      const s = Math.max(window.innerWidth, window.innerHeight) * 0.085;
      let px = mx, py = my;
      if (coarse || now - lastMove > 4000) {
        const u = (Math.sin(t * 0.45) + 1) / 2;
        const a = centers[N - 1], b = centers[0];
        if (a && b) { px = a.x + (b.x - a.x) * u; py = a.y + (b.y - a.y) * u; }
      }
      const h = dt / 4;
      for (let i = 0; i < N; i++) {
        const c = centers[i]; if (!c) continue;
        const introTarget = t > 0.25 + (N - i) * 0.035 ? 0 : window.innerHeight * 0.7;
        let infl = 0;
        if (px > -999) { const dx = c.x - px, dy = (c.y - py) * 0.55; infl = Math.exp(-(dx * dx + dy * dy) / (s * s)); }
        const liftTarget = window.innerHeight * 0.075 * infl;
        for (let k = 0; k < 4; k++) {
          v[i] += ((introTarget - y[i]) * K - v[i] * C) * h; y[i] += v[i] * h;
          lv[i] += ((liftTarget - lift[i]) * K - lv[i] * C) * h; lift[i] += lv[i] * h;
        }
        const ty = Math.round(y[i] - lift[i]);
        if (ty !== lastTy[i]) { lastTy[i] = ty; rises[i].style.transform = `translateY(${ty}px)`; }
        // rAF-пружина без CSS-transition (transitionend не наступает), поэтому will-change
        // снимаем по факту покоя: скорости ниже eps несколько кадров подряд.
        if (Math.abs(v[i]) + Math.abs(lv[i]) < 0.5) rest[i]++; else rest[i] = 0;
        const need = rest[i] < 8 ? 1 : 0;
        if (need !== wc[i]) { wc[i] = need; rises[i].style.willChange = need ? "transform" : "auto"; }
      }
    }
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", measure);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", onLeave);
      window.removeEventListener("blur", onLeave);
    };
  }, []);

  return (
    <div id="books" aria-hidden="true" ref={wrapRef}>
      {BOOKS.map((b, i) => {
        const fs = `calc(var(--cw2) * ${b.t.length > 13 ? 0.125 : 0.155})`;
        const [x0, y0] = bookXY(i);
        return (
          <div className="bookw" data-i={i} key={i}
            style={{ left: `${x0}px`, top: `${y0}px`, zIndex: 200 - i, transform: `scale(${(1 - i * 0.02).toFixed(3)})` }}>
            <div className="brise">{i === 0 ? <img className="bimg" src={book0} alt="" /> : <div className="b3d">
              <div className="bface f-pages"></div>
              <div className="bface f-top"></div>
              <div className="bface f-spine" style={{ background: shade(b.bg, 0.62) }}></div>
              <div className="bface f-back" style={{ background: shade(b.bg, 0.5) }}></div>
              <div className="bface f-cover" style={{ background: b.bg, color: b.fg }}>
                <div className="cover2x">
                  <div className="cover">
                    <div className="deco" dangerouslySetInnerHTML={{ __html: decoSVG(b.deco, b.fg) }}></div>
                    <div className="cs" style={{ fontSize: "calc(var(--cw2)*.052)", opacity: 0.85 }}>Кафедра · курс</div>
                    <div>
                      <div className="ct" style={{ fontSize: fs }}>{b.t}</div>
                      <div className="ca" style={{ fontSize: "calc(var(--cw2)*.055)", opacity: 0.75, marginTop: "6%" }}>{b.s}</div>
                    </div>
                  </div>
                </div>
              </div>
            </div>}</div>
          </div>
        );
      })}
    </div>
  );
}
