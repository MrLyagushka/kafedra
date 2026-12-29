import json
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="demo"][data-role="tutor"]')
    pg.wait_for_timeout(800)
    out = pg.evaluate("""async () => {
        const r = await fetch('/api/state', { headers: { Authorization: 'Bearer ' + localStorage.getItem('kafedra.token.v1') } });
        const j = await r.json();
        return { status: r.status, hws: (j.db.homeworks || []).map(h => ({ title: h.title, kind: h.kind, qs: (h.questions || []).map(q => ({ t: q.text, c: q.correct, o: q.options })) })) };
    }""")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    b.close()
print("DIAG HWSTATE OK")
