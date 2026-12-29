from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"


def login(pg, role):
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click(f'[data-action="demo"][data-role="{role}"]')
    pg.wait_for_timeout(800)


with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, role, tag in [(390, 844, "tutor", "m"), (320, 700, "student", "s"), (1150, 800, "tutor", "t"), (1250, 800, "tutor", "w"), (1440, 900, "tutor", "d")]:
        pg = b.new_page(viewport={"width": w, "height": h})
        login(pg, role)
        m = pg.evaluate("""() => ({
            sw: document.documentElement.scrollWidth, iw: window.innerWidth,
            burger: getComputedStyle(document.querySelector('.tb-burger')).display,
            order: Array.from(document.querySelectorAll('.topbar > button[data-action]')).map(e => e.dataset.action),
        })""")
        print(tag, w, m, "OVERFLOW" if m["sw"] > m["iw"] else "ok")
        if w <= 1200:
            pg.click('[data-action="menu"]')
            pg.wait_for_timeout(250)
            items = pg.eval_on_selector_all(".topmenu .btn", "els => els.map(e => e.textContent.trim())")
            print(tag, "menu:", items)
            if tag == "m":
                pg.screenshot(path=".qwen/tmp/cr_m_open.png", clip={"x": 0, "y": 0, "width": w, "height": 560})
            pg.click('.topmenu [data-action="dash"]')
            pg.wait_for_timeout(400)
            print(tag, "after Курсы: menu", pg.eval_on_selector_all(".topmenu", "e => e.length"),
                  "head:", pg.eval_on_selector(".main", "e => e.textContent.slice(0, 30)"))
        else:
            pg.screenshot(path=f".qwen/tmp/cr_{tag}_bar.png", clip={"x": 0, "y": 0, "width": w, "height": 70})
        pg.close()
    b.close()
print("COURSES SHOTS OK")
