import pathlib
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"
TMP = pathlib.Path(".qwen/tmp")

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="demo"][data-role="tutor"]')
    pg.wait_for_timeout(800)
    pg.click('[data-action="open-course"]')
    pg.wait_for_timeout(500)
    pg.click('[data-action="new-lesson"]')
    pg.wait_for_timeout(300)
    boxes = pg.locator('.modal input[type="checkbox"]:not(#l-repeat):not(.wd-check)')
    for i in range(boxes.count()):
        boxes.nth(i).check()
    pg.fill("#l-topic", "Производная и предел")
    pg.set_input_files("#l-files", str(TMP / "konspekt.txt"))
    pg.wait_for_timeout(200)
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(900)
    print("modalroot:", pg.eval_on_selector("#modalroot", "e => e.className"))
    print("modal text:", pg.eval_on_selector(".modal", "e => e.textContent.slice(0, 160)") if pg.locator(".modal").count() else "closed")
    print("toasts:", pg.eval_on_selector_all(".toast", "els => els.map(e => e.textContent)"))
    pg.click('[data-action="tab"][data-tab="schedule"]')
    pg.wait_for_timeout(400)
    print("rows:", pg.locator(".row").count(), "clips:", pg.locator('[data-action="lesson-files"]').count())
    print("row0:", pg.eval_on_selector(".row", "e => e.textContent.slice(0, 120)") if pg.locator(".row").count() else "-")
    keys = pg.evaluate("() => Object.keys(localStorage)")
    print("ls keys:", keys)
    st = pg.evaluate("""async (keys) => {
        const k = keys.find(k => /tok/i.test(k));
        const r = await fetch('/api/state', { method: 'POST', headers: { Authorization: 'Bearer ' + localStorage.getItem(k), 'Content-Type': 'application/json' }, body: '{}' });
        const j = await r.json();
        const ls = j.lessons || [];
        const l = ls[ls.length - 1];
        return l ? { keys: Object.keys(l), studentIds: l.studentIds, studentId: l.student_id ?? l.studentId, files: l.files } : null;
    }""", keys)
    print("last lesson:", st)
    pg.screenshot(path=str(TMP / "diag_after_submit.png"), clip={"x": 300, "y": 0, "width": 840, "height": 900})
    b.close()
print("DIAG OK")
