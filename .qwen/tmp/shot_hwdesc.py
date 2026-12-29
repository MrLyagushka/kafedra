import json
import pathlib
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"
TMP = pathlib.Path(".qwen/tmp")
JSON_TEST = json.dumps({"title": "Из JSON", "kind": "test", "desc": "Описание из JSON",
                        "questions": [{"text": "3*3?", "qtype": "input", "correct": "9"}]}, ensure_ascii=False)


def login(pg, role):
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click(f'[data-action="demo"][data-role="{role}"]')
    pg.wait_for_timeout(800)


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg, "tutor")
    pg.click('[data-action="open-course"]')
    pg.wait_for_timeout(500)
    pg.click('[data-action="tab"][data-tab="hw"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="new-hw"]')
    pg.wait_for_timeout(300)
    pg.select_option("#h-kind", "test")
    pg.wait_for_timeout(200)
    print("desc visible for test:", pg.is_visible("#h-desc"), "| required:", pg.eval_on_selector("#h-desc", "e => e.required"))
    pg.fill("#h-title", "Тест с описанием")
    pg.fill("#h-desc", "Пояснение: решите устно")
    pg.fill(".qcard:nth-child(1) .q-text", "2+2?")
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(700)
    pg.click('[data-action="open-hw"]')
    pg.wait_for_timeout(300)
    print("detail desc:", pg.input_value("#hd-desc"))
    pg.fill("#hd-desc", "Обновлённое пояснение")
    pg.click('[data-action="hw-save-desc"]')
    pg.wait_for_timeout(600)
    print("save toast:", pg.eval_on_selector_all(".toast", "els => els.map(e => e.textContent)"))
    pg.screenshot(path=str(TMP / "hd_edit.png"), clip={"x": 300, "y": 0, "width": 840, "height": 700})
    pg.click('.modal [data-action="close-modal"]')
    pg.wait_for_timeout(200)
    # JSON paste with desc for test
    pg.click('[data-action="new-hw"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="hw-paste-json"]')
    pg.fill("#h-json", JSON_TEST)
    pg.click('[data-action="hw-apply-json"]')
    pg.wait_for_timeout(300)
    print("json desc for test:", pg.input_value("#h-desc"), "| kind:", pg.input_value("#h-kind"))
    pg.click('.modal [data-action="close-modal"]')
    pg.wait_for_timeout(200)
    pg.close()
    # student sees updated desc
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg, "student")
    pg.click('[data-action="open-course"]')
    pg.wait_for_timeout(500)
    pg.click('[data-action="tab"][data-tab="hw"]')
    pg.wait_for_timeout(300)
    pg.click('[data-action="submit-hw"]')
    pg.wait_for_timeout(300)
    print("student sees desc:", pg.eval_on_selector(".modal", "e => e.textContent.includes('Обновлённое пояснение')"))
    pg.close()
    b.close()
    print("pageerrors:", errs if errs else "none")
print("HWDESC SHOTS OK")
