import time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.goto("http://127.0.0.1:8010/")
    samples = pg.evaluate("""() => new Promise(res => {
        const el = document.querySelectorAll('.brise')[8]; const out = []; let n = 0;
        function f() { out.push(el.style.transform); if (++n < 70) requestAnimationFrame(f); else res(out); }
        requestAnimationFrame(f); })""")
    frac = sum("." in s for s in samples)
    pg.wait_for_timeout(2500)
    kb = pg.evaluate("performance.getEntriesByType('resource').filter(r=>r.name.endsWith('.webp')).reduce((s,r)=>s+r.transferSize,0)") // 1024
    pg.screenshot(path=".qwen/tmp/wave_d.png", clip={"x": 620, "y": 330, "width": 820, "height": 570})
    print("webp KB:", kb, "frac frames:", frac, "/70 distinct:", len(set(samples)))
    pg.close()

    pg = b.new_page(viewport={"width": 1440, "height": 900})
    cdp = pg.context.new_cdp_session(pg)
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 400, "downloadThroughput": 200 * 1024, "uploadThroughput": 100 * 1024})
    pg.goto("http://127.0.0.1:8010/")
    pg.wait_for_timeout(600)
    print("loading@600ms:", pg.evaluate("document.getElementById('books').classList.contains('loading')"))
    pg.screenshot(path=".qwen/tmp/wave_shim.png", clip={"x": 620, "y": 330, "width": 820, "height": 570})
    pg.wait_for_timeout(3000)
    print("loading@3.6s:", pg.evaluate("document.getElementById('books').classList.contains('loading')"))
    pg.screenshot(path=".qwen/tmp/wave_slow.png", clip={"x": 620, "y": 330, "width": 820, "height": 570})
    pg.close()

    pg = b.new_page(viewport={"width": 390, "height": 844})
    pg.goto("http://127.0.0.1:8010/")
    pg.wait_for_timeout(3000)
    pg.screenshot(path=".qwen/tmp/wave_m.png", clip={"x": 0, "y": 400, "width": 390, "height": 444})
    pg.close()
    b.close()
