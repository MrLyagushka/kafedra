from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, name in [(390, 844, "pill_m"), (320, 568, "pill_s"), (1440, 900, "pill_d")]:
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.goto("http://127.0.0.1:8010/")
        pg.wait_for_timeout(2500)
        ov = pg.evaluate("document.documentElement.scrollWidth > window.innerWidth")
        pg.screenshot(path=f".qwen/tmp/{name}.png", clip={"x": 0, "y": 0, "width": w, "height": 120})
        print(name, "overflow:", ov)
        pg.close()
    b.close()
