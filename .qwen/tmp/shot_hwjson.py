import json
import pathlib
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"
TMP = pathlib.Path(".qwen/tmp")

GOOD_TEST = """```json
{
  "title": "Тест: производная",
  "kind": "test",
  "questions": [
    { "text": "Чему равна производная x^2?", "qtype": "input", "correct": "2x" },
    { "text": "Выберите верное равенство", "qtype": "choice", "options": ["(x^3)' = 3x^2", "(x^3)' = x^2", "(x^3)' = 3x"], "correctIndex": 0 }
  ]
}
```"""
BAD = json.dumps({
    "title": "Длинное название " + "x" * 120,
    "kind": "test",
    "questions": [
        {"text": "Q1", "qtype": "choice", "options": ["один"], "correct": "нет такого"},
        {"text": "", "qtype": "input"},
    ],
}, ensure_ascii=False)
GOOD_TEXT = json.dumps({"title": "Читать главу 3", "kind": "text", "desc": "Прочитать главу 3 и выписать определения."}, ensure_ascii=False)


def login(pg, role):
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click(f'[data-action="demo"][data-role="{role}"]')
    pg.wait_for_timeout(800)


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=URL)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg, "tutor")
    pg.click('[data-action="open-course"]')
    pg.wait_for_timeout(500)
    pg.click('[data-action="tab"][data-tab="hw"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="new-hw"]')
    pg.wait_for_timeout(300)
    print("buttons:", pg.locator('[data-action="hw-copy-prompt"]').count(), pg.locator('[data-action="hw-paste-json"]').count())
    pg.click('[data-action="hw-copy-prompt"]')
    pg.wait_for_timeout(400)
    clip = pg.evaluate("() => navigator.clipboard.readText()")
    print("prompt ok:", clip.startswith("Опиши задание здесь"), '"questions"' in clip, "len", len(clip))
    pg.click('[data-action="hw-paste-json"]')
    pg.wait_for_timeout(200)
    print("textarea:", pg.locator("#h-json").count())
    # broken json
    pg.fill("#h-json", '{"title": ')
    pg.click('[data-action="hw-apply-json"]')
    pg.wait_for_timeout(200)
    print("broken errs:", pg.eval_on_selector_all(".hw-errs li", "els => els.map(e => e.textContent)"))
    print("title untouched:", pg.input_value("#h-title") == "")
    # semantically bad
    pg.fill("#h-json", BAD)
    pg.click('[data-action="hw-apply-json"]')
    pg.wait_for_timeout(200)
    bad_errs = pg.eval_on_selector_all(".hw-errs li", "els => els.map(e => e.textContent)")
    print("bad errs:", len(bad_errs), bad_errs)
    print("kind untouched:", pg.input_value("#h-kind") == "text")
    pg.screenshot(path=str(TMP / "hw_errors.png"), clip={"x": 300, "y": 0, "width": 840, "height": 900})
    # good fenced test json
    pg.fill("#h-json", GOOD_TEST)
    pg.click('[data-action="hw-apply-json"]')
    pg.wait_for_timeout(300)
    print("paste hidden:", pg.locator("#h-json").count() == 0)
    print("title:", pg.input_value("#h-title"), "| kind:", pg.input_value("#h-kind"))
    print("qcards:", pg.locator(".qcard").count())
    print("q texts:", pg.eval_on_selector_all(".q-text", "els => els.map(e => e.value)"))
    print("q1 correct:", pg.eval_on_selector(".qcard:nth-child(1) .q-correct", "e => e.value"))
    print("q2 opts:", pg.eval_on_selector_all(".qcard:nth-child(2) .q-opt", "els => els.map(e => e.value)"))
    print("q2 radio:", pg.eval_on_selector(".qcard:nth-child(2) input[type=radio]:checked", "e => e.value"))
    pg.screenshot(path=str(TMP / "hw_filled.png"), clip={"x": 300, "y": 0, "width": 840, "height": 900})
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(700)
    print("toasts:", pg.eval_on_selector_all(".toast", "els => els.map(e => e.textContent)"))
    # good text json
    pg.click('[data-action="tab"][data-tab="hw"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="new-hw"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="hw-paste-json"]')
    pg.fill("#h-json", GOOD_TEXT)
    pg.click('[data-action="hw-apply-json"]')
    pg.wait_for_timeout(300)
    print("text kind:", pg.input_value("#h-kind"), "| desc:", pg.input_value("#h-desc"))
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(700)
    st = pg.evaluate("""async () => {
        const r = await fetch('/api/state', { headers: { Authorization: 'Bearer ' + localStorage.getItem('kafedra.token.v1') } });
        const j = await r.json();
        return (j.db.homeworks || []).map(h => ({ title: h.title, kind: h.kind, qs: (h.questions || []).map(q => ({ t: q.text, c: q.correct, o: q.options })) }));
    }""")
    print("server hws:", json.dumps(st, ensure_ascii=False))
    pg.close()
    b.close()
    print("pageerrors:", errs if errs else "none")
print("HWJSON SHOTS OK")
