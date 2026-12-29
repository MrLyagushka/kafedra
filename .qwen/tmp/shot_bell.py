from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"

with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, tag in [(390, 844, "m"), (320, 700, "s"), (1024, 768, "t"), (1440, 900, "d")]:
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.goto(URL)
        pg.wait_for_timeout(600)
        pg.click('[data-action="go-auth"][data-tab="login"]')
        pg.wait_for_timeout(300)
        pg.click('[data-action="demo"][data-role="tutor"]')
        pg.wait_for_timeout(800)
        pg.click('[data-action="bell"]')
        pg.wait_for_timeout(250)
        r = pg.eval_on_selector(".bellpanel", "e => { const b = e.getBoundingClientRect(); return {l: Math.round(b.left), r: Math.round(b.right), t: Math.round(b.top), w: Math.round(b.width)}; }")
        ok = r["l"] >= 0 and r["r"] <= w
        print(tag, w, r, "ok" if ok else "OFFSCREEN")
        pg.screenshot(path=f".qwen/tmp/bell_{tag}.png", clip={"x": 0, "y": 0, "width": w, "height": min(h, 560)})
        pg.close()
    b.close()
print("BELL SHOTS OK")
