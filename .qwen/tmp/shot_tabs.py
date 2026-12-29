from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"

with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, tag in [(320, 700, "s"), (390, 844, "m"), (1440, 900, "d")]:
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.goto(URL)
        pg.wait_for_timeout(600)
        pg.click('[data-action="go-auth"][data-tab="login"]')
        pg.wait_for_timeout(300)
        pg.click('[data-action="demo"][data-role="tutor"]')
        pg.wait_for_timeout(800)
        pg.click('[data-action="open-course"]')
        pg.wait_for_timeout(500)
        m = pg.evaluate("""() => { const e = document.querySelector('.tabs');
            e.scrollBy(0, 50); e.scrollBy(50, 0);
            const r = {sw: e.scrollWidth, cw: e.clientWidth, sh: e.scrollHeight, ch: e.clientHeight, st: e.scrollTop, sl: e.scrollLeft};
            e.scrollLeft = 0; return r; }""")
        vscroll = m["sh"] > m["ch"] or m["st"] != 0
        hscroll = m["sw"] > m["cw"]
        print(tag, w, m, "VSCROLL!" if vscroll else "no-v", "h-auto:" + ("on" if hscroll else "off"))
        box = pg.eval_on_selector(".tabs", "e => { const b = e.getBoundingClientRect(); return {x: b.x, y: b.y, w: b.width, h: b.height}; }")
        pg.screenshot(path=f".qwen/tmp/tabs_{tag}.png", clip={"x": 0, "y": max(0, box["y"] - 8), "width": w, "height": box["h"] + 16})
        pg.close()
    b.close()
print("TABS SHOTS OK")
