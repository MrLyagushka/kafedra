from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"


def login(pg, role):
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click(f'[data-action="demo"][data-role="{role}"]')
    pg.wait_for_timeout(800)


def metrics(pg):
    return pg.evaluate("""() => ({
        scrollW: document.documentElement.scrollWidth,
        innerW: window.innerWidth,
        barH: document.querySelector('.topbar').getBoundingClientRect().height,
        burger: getComputedStyle(document.querySelector('.tb-burger')).display,
        cal: getComputedStyle(document.querySelector('.topbar [data-action="calendar"]')).display,
    })""")


with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, role, tag in [(390, 844, "tutor", "m"), (320, 700, "student", "s"), (1024, 768, "tutor", "t"), (1440, 900, "tutor", "d")]:
        pg = b.new_page(viewport={"width": w, "height": h})
        login(pg, role)
        m = metrics(pg)
        print(tag, w, m, "OVERFLOW" if m["scrollW"] > m["innerW"] else "ok")
        if w <= 1100:
            pg.click('[data-action="menu"]')
            pg.wait_for_timeout(250)
            items = pg.eval_on_selector_all(".topmenu .btn", "els => els.map(e => e.textContent.trim())")
            print(tag, "menu:", items)
            pg.screenshot(path=f".qwen/tmp/bg_{tag}_open.png", clip={"x": 0, "y": 0, "width": w, "height": min(h, 560)})
            pg.click('.topmenu [data-action="calendar"]')
            pg.wait_for_timeout(400)
            closed = pg.eval_on_selector_all(".topmenu", "e => e.length")
            view = pg.evaluate("() => document.querySelector('.cal-grid, .calendar, [class*=cal]') !== null")
            print(tag, "after click: menu nodes", closed, "cal view", view)
            pg.screenshot(path=f".qwen/tmp/bg_{tag}_cal.png", clip={"x": 0, "y": 0, "width": w, "height": min(h, 560)})
        else:
            pg.screenshot(path=f".qwen/tmp/bg_{tag}_bar.png", clip={"x": 0, "y": 0, "width": w, "height": 120})
        pg.close()
    b.close()
print("BURGER SHOTS OK")
