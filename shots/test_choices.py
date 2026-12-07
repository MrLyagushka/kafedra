import asyncio, os, pathlib, tempfile, time
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000/"
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")
TITLE = f"Тест: варианты {int(time.time())}"
TMP = pathlib.Path(tempfile.mkdtemp(prefix="kafedra-q-"))
QF = TMP / "question1.txt"; QF.write_text("УСЛОВИЕ ВОПРОСА 1 (файл)", encoding="utf-8")

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errs = []
        pt = await (await b.new_context(viewport={"width":1440,"height":900})).new_page()
        ps = await (await b.new_context(viewport={"width":1440,"height":900})).new_page()
        for pg in (pt, ps):
            pg.on("pageerror", lambda e: errs.append(str(e)))
        await pt.goto(URL); await ps.goto(URL); await pt.wait_for_timeout(1200)
        await pt.click('[data-action="go-auth"][data-tab="login"]')
        await pt.click('[data-action="demo"][data-role="tutor"]')
        await ps.click('[data-action="go-auth"][data-tab="login"]')
        await ps.click('[data-action="demo"][data-role="student"]')
        await pt.wait_for_timeout(500); await ps.wait_for_timeout(500)

        # репетитор: вопрос с вводом + правильным ответом + файлом; вопрос с вариантами
        await pt.click('[data-action="open-course"]')
        await pt.click('[data-action="tab"][data-tab="hw"]')
        await pt.click('[data-action="new-hw"]')
        await pt.select_option('#h-kind', 'test')
        await pt.fill('#h-title', TITLE)
        await pt.fill('#qwrap .qcard:nth-child(1) .q-text', 'Раскройте (a+b)²')
        await pt.fill('#qwrap .qcard:nth-child(1) .q-correct', 'a²+2ab+b²')
        await pt.set_input_files('#qwrap .qcard:nth-child(1) .q-files', str(QF))
        await pt.click('[data-action="add-question"]')
        card2 = '#qwrap .qcard:nth-child(2)'
        await pt.fill(card2 + ' .q-text', 'Разложите x²−9')
        await pt.select_option(card2 + ' .q-type', 'choice')
        opts = pt.locator(card2 + ' .q-opt')
        await opts.nth(0).fill('(x−3)(x+3)')
        await opts.nth(1).fill('x²+9')
        await pt.click(card2 + ' [data-action="add-option"]')
        await opts.nth(2).fill('(x−9)(x+1)')
        await pt.check(card2 + ' .qopt:nth-child(1) input[type="radio"]')
        await pt.screenshot(path="shots/40-test-builder.png")
        await pt.click('form[data-form="hw"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        print("TEST CREATED:", await pt.locator(".row .t", has_text=TITLE).count() == 1)

        # ученик до сдачи: правильные ответы НЕ видны
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        hidden = await ps.evaluate("""(t) => {
          const h = db.homeworks.find(x => x.title === t);
          return h.questions.every(q => q.correct === undefined);
        }""", TITLE)
        print("CORRECT HIDDEN BEFORE SUBMIT:", hidden)
        await ps.click('[data-action="open-course"]')
        await ps.click('[data-action="tab"][data-tab="hw"]')
        await ps.locator(".row", has_text=TITLE).locator('[data-action="submit-hw"]').click()
        await ps.wait_for_timeout(400)
        qfile = await ps.locator('#modalroot .filechip', has_text="question1.txt").count()
        radios = await ps.locator('#modalroot input[type="radio"]').count()
        print("STUDENT SEES Q-FILE / RADIOS:", qfile == 1, radios == 3)
        await ps.fill('input[data-q]', 'a²+2ab+b²')
        await ps.check('#modalroot input[name^="ans-"][value="x²+9"]')
        await ps.screenshot(path="shots/41-student-choice.png")
        await ps.click('form[data-form="submission"] button[type="submit"]')
        await ps.wait_for_timeout(700)

        # ученик после сдачи: бейджы верно/неверно
        await ps.locator(".row", has_text=TITLE).locator('[data-action="submit-hw"]').click()
        await ps.wait_for_timeout(400)
        badges = await ps.locator('#modalroot .qbadge').all_inner_texts()
        print("STUDENT SELF-CHECK BADGES:", badges)
        dl = await ps.evaluate("""async () => {
          const chip = [...document.querySelectorAll('#modalroot .filechip')].find(c => c.textContent.includes('question1.txt'));
          const tok = localStorage.getItem('kafedra.token.v1');
          const r = await fetch('/api/files/' + chip.dataset.id, { headers: { Authorization: 'Bearer ' + tok } });
          return { ok: r.ok, txt: await r.text() };
        }""")
        print("STUDENT DOWNLOADS Q-FILE:", dl["ok"], dl["txt"] == QF.read_text(encoding="utf-8"))
        await ps.click('[data-action="close-modal"]')

        # репетитор: автопроверка 1/2, правильные ответы, файл вопроса
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        await pt.locator(".row", has_text=TITLE).locator('[data-action="open-hw"]').click()
        await pt.wait_for_timeout(400)
        auto = await pt.locator(".gmeta", has_text="автопроверка 1/2").count()
        correct_line = await pt.locator(".gmeta", has_text="Правильный ответ: (x−3)(x+3)").count()
        print("TUTOR AUTO 1/2 / CORRECT LINE:", auto == 1, correct_line == 1)
        await pt.screenshot(path="shots/42-tutor-choice-review.png")
        await pt.select_option('form[data-form="grade"] select[name="grade"]', "4")
        await pt.fill('form[data-form="grade"] input[name="comment"]', 'Второй вопрос — повтори формулы.')
        await pt.click('form[data-form="grade"] button[type="submit"]')
        await pt.wait_for_timeout(600)
        await pt.click('[data-action="close-modal"]')
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        print("STUDENT SEES GRADE 4:", await ps.locator(".status", has_text="Оценено: 4").count() >= 1)

        import sqlite3
        c = sqlite3.connect(DB)
        print("Q TYPES:", c.execute("SELECT qtype, correct, options FROM questions WHERE hw_id IN (SELECT id FROM homeworks WHERE title=?)", (TITLE,)).fetchall())
        print("Q FILES:", c.execute("SELECT name, size FROM files WHERE owner_type='question'").fetchall())
        c.close()
        await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())