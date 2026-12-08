import asyncio, json, os, time, sqlite3
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000/"
TS = int(time.time())
TITLE = f"Промт тест {TS}"
DESC = "Решите примеры. Ответ — число без единиц измерения, десятичная запятая. В вопросе с выбором отметьте один вариант."
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")

GOOD = {
    "title": TITLE, "kind": "test", "desc": DESC,
    "questions": [
        {"text": "2+2=?", "qtype": "input", "correct": "4"},
        {"text": "Сколько будет 2+2?", "qtype": "choice", "options": ["4", "5"], "correct": "4"},
    ],
}
BAD_TEST = {"title": TITLE, "kind": "test", "questions": [{"text": "2+2=?", "qtype": "input", "correct": "4"}]}
BAD_TEXT = {"title": TITLE, "kind": "text"}

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errs = []
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, permissions=["clipboard-read", "clipboard-write"])
        pt = await ctx.new_page()
        pt.on("pageerror", lambda e: errs.append(str(e)))
        await pt.goto(URL); await pt.wait_for_timeout(1200)
        await pt.click('[data-action="go-auth"][data-tab="login"]')
        await pt.click('[data-action="demo"][data-role="tutor"]')
        await pt.wait_for_timeout(500)
        await pt.click('[data-action="open-course"]')
        await pt.click('[data-action="tab"][data-tab="hw"]')
        await pt.click('[data-action="new-hw"]')
        await pt.wait_for_timeout(300)

        # промт содержит указание про описание и формат ответов
        await pt.click('[data-action="hw-copy-prompt"]')
        await pt.wait_for_timeout(300)
        prompt = await pt.evaluate("navigator.clipboard.readText()")
        print("PROMPT: desc required:", "обязательная строка до 2000 символов при любом kind" in prompt)
        print("PROMPT: answer format rule:", "как правильно заполнять ответы и в каком формате" in prompt)

        # вставка теста без desc отклоняется, форма не меняется
        await pt.fill('#h-title', 'Черновик')
        await pt.click('[data-action="hw-paste-json"]')
        await pt.fill('#h-json', json.dumps(BAD_TEST, ensure_ascii=False))
        await pt.click('[data-action="hw-apply-json"]')
        await pt.wait_for_timeout(200)
        err = await pt.locator(".hw-errs li", has_text="desc обязательно").count()
        title_kept = await pt.input_value('#h-title')
        print("PASTE: test without desc rejected:", err == 1 and title_kept == "Черновик")

        # вставка text без desc тоже отклоняется
        await pt.fill('#h-json', json.dumps(BAD_TEXT, ensure_ascii=False))
        await pt.click('[data-action="hw-apply-json"]')
        await pt.wait_for_timeout(200)
        print("PASTE: text without desc rejected:", await pt.locator(".hw-errs li", has_text="desc обязательно").count() == 1)

        # вставка с desc заполняет форму
        await pt.fill('#h-json', json.dumps(GOOD, ensure_ascii=False))
        await pt.click('[data-action="hw-apply-json"]')
        await pt.wait_for_timeout(300)
        print("PASTE: title/desc filled:", await pt.input_value('#h-title') == TITLE and await pt.input_value('#h-desc') == DESC)
        print("PASTE: kind=test:", await pt.input_value('#h-kind') == "test")
        cards = pt.locator(".qcard")
        print("PASTE: 2 questions:", await cards.count() == 2)
        print("PASTE: input correct:", await cards.nth(0).locator(".q-correct").input_value() == "4")
        print("PASTE: choice options+radio:", await cards.nth(1).locator(".q-opt").count() == 2
              and await cards.nth(1).locator('input[type="radio"]:checked').input_value() == "0")
        await pt.screenshot(path="shots/45-hw-prompt-paste.png")

        # выдаём и проверяем desc в БД
        await pt.click('form[data-form="hw"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        c = sqlite3.connect(DB)
        row = c.execute("SELECT id, descr, kind FROM homeworks WHERE title=?", (TITLE,)).fetchone()
        print("DB: hw desc saved:", bool(row) and row[1] == DESC and row[2] == "test")
        if row:
            hid = row[0]
            print("DB: 2 questions:", c.execute("SELECT COUNT(*) FROM questions WHERE hw_id=?", (hid,)).fetchone()[0] == 2)
            # уборка только своих тестовых записей
            for (sid,) in c.execute("SELECT id FROM submissions WHERE hw_id=?", (hid,)).fetchall():
                c.execute("DELETE FROM submission_versions WHERE sub_id=?", (sid,))
                c.execute("DELETE FROM files WHERE owner_type='submission' AND owner_id=?", (sid,))
            c.execute("DELETE FROM submissions WHERE hw_id=?", (hid,))
            c.execute("DELETE FROM questions WHERE hw_id=?", (hid,))
            c.execute("DELETE FROM files WHERE owner_type='hw' AND owner_id=?", (hid,))
            c.execute("DELETE FROM notifications WHERE link LIKE ?", ('%"hwId": "' + hid + '"%',))
            c.execute("DELETE FROM homeworks WHERE id=?", (hid,))
            c.commit()
            print("CLEANUP: hw removed:", c.execute("SELECT COUNT(*) FROM homeworks WHERE title=?", (TITLE,)).fetchone()[0] == 0)
        c.close()
        await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())
