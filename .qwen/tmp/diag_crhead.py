import json
import pathlib
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"
TMP = pathlib.Path(".qwen/tmp")

with sync_playwright() as p:
    b = p.chromium.launch()
    for w in (390, 320):
        pg = b.new_page(viewport={"width": w, "height": 844})
        pg.goto(URL)
        pg.wait_for_timeout(600)
        pg.click('[data-action="go-auth"][data-tab="login"]')
        pg.wait_for_timeout(300)
        pg.click('[data-action="demo"][data-role="tutor"]')
        pg.wait_for_timeout(800)
        pg.click('[data-action="open-course"]')
        pg.wait_for_timeout(500)
        m = pg.evaluate("""() => {
            const r = s => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); return { l: Math.round(b.left), r: Math.round(b.right), w: Math.round(b.width) }; };
            const ph = document.querySelector('.pagehead');
            const cs = getComputedStyle(ph);
            return { vw: innerWidth, docSW: document.documentElement.scrollWidth,
                     ph: { sw: ph.scrollWidth, cw: ph.clientWidth, wrap: cs.flexWrap, dir: cs.flexDirection, just: cs.justifyContent },
                     left: r('.pagehead > div:first-child'), right: r('.pagehead > div:last-child'),
                     h1: r('.pagehead h1'), pill: r('.codepill'), del: r('[data-action="delete-course"]'),
                     pillWS: getComputedStyle(document.querySelector('.codepill')).whiteSpace };
        }""")
        print(w, json.dumps(m, ensure_ascii=False))
        pg.screenshot(path=str(TMP / f"crhead_{w}.png"), full_page=False)
        pg.close()
    b.close()
print("CRHEAD DIAG OK")
