import json
import pathlib
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"
TMP = pathlib.Path(".qwen/tmp")

MET = """() => {
    const r = s => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.right)]; };
    return { vw: innerWidth, sw: document.documentElement.scrollWidth, pill: r('.codepill'), del: r('[data-action="delete-course"]'), left: r('.pagehead > div:first-child') };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 390, "height": 844})
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="demo"][data-role="tutor"]')
    pg.wait_for_timeout(800)
    pg.click('[data-action="open-course"]')
    pg.wait_for_timeout(500)
    # длинное название как у реального курса
    pg.click('[data-action="edit-course"]')
    pg.wait_for_timeout(300)
    pg.fill('.modal input[name="title"]', "Подготовка к профильному ЕГЭ по математике")
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(600)
    for w in (320, 360, 390, 412, 430, 480, 600, 760, 800, 900, 1000, 1100, 1200):
        pg.set_viewport_size({"width": w, "height": 844})
        pg.wait_for_timeout(250)
        m = pg.evaluate(MET)
        flag = "OVERFLOW" if m["sw"] > m["vw"] or (m["pill"] and m["pill"][1] > m["vw"]) or (m["del"] and m["del"][1] > m["vw"]) else "ok"
        print(w, flag, json.dumps(m))
        if flag == "OVERFLOW":
            pg.screenshot(path=str(TMP / f"crhead_ov_{w}.png"))
    # экстремальный кейс: длинное слово без пробелов
    pg.click('[data-action="edit-course"]')
    pg.wait_for_timeout(300)
    pg.fill('.modal input[name="title"]', "Математика " + "профильныйуровеньподготовки" * 3)
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(600)
    for w in (320, 390):
        pg.set_viewport_size({"width": w, "height": 844})
        pg.wait_for_timeout(250)
        m = pg.evaluate(MET)
        print("longword", w, "OVERFLOW" if m["sw"] > m["vw"] else "ok", json.dumps(m))
    pg.screenshot(path=str(TMP / "crhead_fixed_390.png"))
    pg.close()
    b.close()
print("CRHEAD2 OK")
