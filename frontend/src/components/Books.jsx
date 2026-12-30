/* HERO: ряд Blender-рендеров книг (scripts/gen_books.py) с волной от курсора (пружины).
   CSS-грани заменены на <img> внутри .brise; motion сохранён из прежней CSS-версии.
   Волна стартует после декода всех рендеров (таймаут 2с), до этого — шиммер-силуэты. */
import React, { useEffect, useRef, useState } from "react";
import boxes from "../assets/books/boxes.json";

// bbox силуэта каждой книги в рендере — boxes.json (генерируется из альфы);
// img масштабируется так, чтобы силуэт совпал с CSS-боксом --bw x --bh
const IMGS = Object.entries(import.meta.glob("../assets/books/*.webp", { eager: true, import: "default" }))
  .sort(([a], [b]) => parseInt(a.split("/").pop()) - parseInt(b.split("/").pop()))
  .map(([, v]) => v);

const N = IMGS.length;

// целые px вместо calc(vw/vh); measure() пересчитывает на resize
const bookXY = (i) => [
  Math.round(window.innerWidth * (0.84 - i * 0.06)),
  Math.round(window.innerHeight * (0.63 - i * 0.0105)),
];

export default function Books() {
  const wrapRef = useRef(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const rises = [...wrap.querySelectorAll(".brise")];
    const wrappers = [...wrap.querySelectorAll(".bookw")];
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const coarse = matchMedia("(pointer: coarse)").matches;
    let centers = [];
    /* главная прокручивается: координаты считаем от верха первого экрана */
    const scrolled = () => document.getElementById("landing")?.scrollTop || 0;
    function measure() {
      // целые (чётные) px: растер и offsets ложатся в пиксельную сетку
      const bw = Math.floor(Math.min(185, Math.max(88, window.innerWidth * 0.12)) / 2) * 2;
      const bh = Math.round((bw * 1.5) / 2) * 2;
      const s = document.documentElement.style;
      s.setProperty("--bw", `${bw}px`);
      s.setProperty("--bh", `${bh}px`);
      wrappers.forEach((w, i) => {
        const [x, y0] = bookXY(i); w.style.left = `${x}px`; w.style.top = `${y0}px`;
        const im = w.querySelector(".bimg"), r = boxes[i];
        if (im && r) {
          const ih = Math.round((bh * r.h) / r.bh);
          im.style.height = `${ih}px`;
          im.style.width = `${Math.round((ih * r.w) / r.h)}px`;
          im.style.left = `${-Math.round((bh * r.x) / r.bh)}px`;
          im.style.top = `${-Math.round((bh * r.y) / r.bh)}px`;
        }
      });
      centers = wrappers.map((w) => { const r = w.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + scrolled() + r.height / 2 }; });
    }
    measure();
    window.addEventListener("resize", measure);
    if (reduced) { rises.forEach((r) => { r.style.transform = "none"; }); setReady(true); return () => window.removeEventListener("resize", measure); }

    const y = new Float64Array(N).fill(window.innerHeight * 0.7);
    const v = new Float64Array(N);
    const lift = new Float64Array(N);
    const lv = new Float64Array(N);
    const rest = new Int16Array(N); // кадры покоя подряд
    const wc = new Uint8Array(N); // will-change сейчас выставлен
    const lastTy = new Float64Array(N).fill(1e9);
    let mx = -9999, my = -9999, lastMove = -9999;
    const onMove = (e) => { mx = e.clientX; my = e.clientY + scrolled(); lastMove = performance.now(); };
    const onLeave = () => { mx = my = -9999; };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerleave", onLeave);
    window.addEventListener("blur", onLeave);

    const K = 70, C = 12.5;
    let t0 = 0, prev = 0, raf = 0;
    function frame(now) {
      raf = requestAnimationFrame(frame);
      const landing = document.getElementById("landing");
      if (landing && (landing.classList.contains("gone") || landing.scrollTop > window.innerHeight)) { prev = now; return; }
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
        // rAF-пружина без CSS-transition (transitionend не наступает), поэтому will-change
        // снимаем по факту покоя: скорости ниже eps несколько кадров подряд.
        if (Math.abs(v[i]) + Math.abs(lv[i]) < 0.5) rest[i]++; else rest[i] = 0;
        const need = rest[i] < 8 ? 1 : 0;
        // в движении дробные px (плавность), в покое — целые (чёткий растер)
        const ty = need ? y[i] - lift[i] : Math.round(y[i] - lift[i]);
        if (Math.abs(ty - lastTy[i]) > 0.05) { lastTy[i] = ty; rises[i].style.transform = `translateY(${ty.toFixed(2)}px)`; }
        if (need !== wc[i]) { wc[i] = need; rises[i].style.willChange = need ? "transform" : "auto"; }
      }
    }
    let begun = false, to = 0;
    function begin() {
      if (begun) return;
      begun = true; clearTimeout(to);
      t0 = prev = performance.now();
      setReady(true);
      raf = requestAnimationFrame(frame);
    }
    to = setTimeout(begin, 2000);
    Promise.all([...wrap.querySelectorAll(".bimg")].map((im) => im.decode().catch(() => {}))).then(begin);
    return () => {
      clearTimeout(to);
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", measure);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", onLeave);
      window.removeEventListener("blur", onLeave);
    };
  }, []);

  return (
    <div id="books" className={ready ? undefined : "loading"} aria-hidden="true" ref={wrapRef}>
      {IMGS.map((src, i) => {
        const [x0, y0] = bookXY(i);
        return (
          <div className="bookw" data-i={i} key={i}
            style={{ left: `${x0}px`, top: `${y0}px`, zIndex: 200 - i, transform: `scale(${(1 - i * 0.02).toFixed(3)})` }}>
            <div className="bshim" />
            <div className="brise"><img className="bimg" src={src} alt="" decoding="async" fetchpriority="low" /></div>
          </div>
        );
      })}
    </div>
  );
}
