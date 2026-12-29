from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.goto("http://127.0.0.1:8010/")
    pg.wait_for_timeout(3000)
    pg.screenshot(path=".qwen/tmp/ru_d.png", clip={"x": 620, "y": 330, "width": 820, "height": 570})
    pg.close()
    pg = b.new_page(viewport={"width": 390, "height": 844})
    pg.goto("http://127.0.0.1:8010/")
    pg.wait_for_timeout(3000)
    pg.screenshot(path=".qwen/tmp/ru_m.png", clip={"x": 0, "y": 400, "width": 390, "height": 444})
    pg.close()
    b.close()
print("SHOTS OK")
