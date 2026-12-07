import asyncio, os, pathlib, tempfile, time
from playwright.async_api import async_playwright

TITLE = f"Тест: формулы {int(time.time())}"

URL = "http://127.0.0.1:8000/"
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")
TMP = pathlib.Path(tempfile.mkdtemp(prefix="kafedra-"))
MAT = TMP / "material.txt"; MAT.write_text("МАТЕРИАЛ РЕПЕТИТОРА: формулы сокращённого умножения", encoding="utf-8")
WORK = TMP / "work.txt"; WORK.write_text("РАБОТА УЧЕНИКА: решение приложено", encoding="utf-8")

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

        # репетитор: тест с вопросами + файл-материал
        await pt.click('[data-action="open-course"]')
        await pt.click('[data-action="tab"][data-tab="hw"]')
        await pt.click('[data-action="new-hw"]')
        await pt.select_option('#h-kind', 'test')
        await pt.fill('#h-title', TITLE)
        await pt.fill('#qwrap .qcard:nth-child(1) .q-text', 'Раскройте (a+b)²')
        await pt.click('[data-action="add-question"]')
        await pt.fill('#qwrap .qcard:nth-child(2) .q-text', 'Разложите x²−9 на множители')
        await pt.set_input_files('#h-files', str(MAT))
        await pt.screenshot(path="shots/30-new-test-modal.png")
        await pt.click('form[data-form="hw"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        print("TEST CREATED:", await pt.locator(".row .t", has_text=TITLE).count() == 1)

        # ученик: поля ввода + свой файл
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        await ps.click('[data-action="open-course"]')
        await ps.click('[data-action="tab"][data-tab="hw"]')
        await ps.locator(".row", has_text=TITLE).locator('[data-action="submit-hw"]').click()
        await ps.wait_for_timeout(400)
        inputs = await ps.locator('input[name="ans"]').count()
        print("STUDENT ANSWER FIELDS:", inputs)
        mat_chip = await ps.locator('#modalroot .filechip', has_text="material.txt").count()
        print("STUDENT SEES MATERIAL:", mat_chip == 1)
        fields = ps.locator('input[name="ans"]')
        await fields.nth(0).fill('a²+2ab+b²')
        await fields.nth(1).fill('(x−3)(x+3)')
        await ps.set_input_files('#s-files', str(WORK))
        await ps.screenshot(path="shots/31-student-test.png")
        await ps.click('form[data-form="submission"] button[type="submit"]')
        await ps.wait_for_timeout(700)
        print("STUDENT SUBMITTED:", await ps.locator(".status", has_text="На проверке").count() >= 1)

        # репетитор: ответы по вопросам + файл ученика + скачивание
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        await pt.locator(".row", has_text=TITLE).locator('[data-action="open-hw"]').click()
        await pt.wait_for_timeout(400)
        qa = await pt.locator(".qa .qv", has_text="a²+2ab+b²").count()
        work_chip = await pt.locator('#modalroot .filechip', has_text="work.txt").count()
        print("TUTOR SEES ANSWERS/WORK FILE:", qa == 1, work_chip == 1)
        await pt.screenshot(path="shots/32-tutor-test-review.png")
        dl = await pt.evaluate("""async () => {
          const chip = [...document.querySelectorAll('#modalroot .filechip')].find(c => c.textContent.includes('work.txt'));
          const id = chip.dataset.id;
          const tok = localStorage.getItem('kafedra.token.v1');
          const r = await fetch('/api/files/' + id, { headers: { Authorization: 'Bearer ' + tok } });
          const txt = await r.text();
          const anon = await fetch('/api/files/' + id);
          return { ok: r.ok, txt, anonStatus: anon.status };
        }""")
        print("DOWNLOAD OK/CONTENT/ANON:", dl["ok"], dl["txt"] == WORK.read_text(encoding="utf-8"), dl["anonStatus"])
        # оценка
        await pt.select_option('form[data-form="grade"] select[name="grade"]', "5")
        await pt.fill('form[data-form="grade"] input[name="comment"]', 'Оба ответа верны!')
        await pt.click('form[data-form="grade"] button[type="submit"]')
        await pt.wait_for_timeout(600)
        await pt.click('[data-action="close-modal"]')
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        print("STUDENT SEES GRADE:", await ps.locator(".status", has_text="Оценено: 5").count() >= 1)

        import sqlite3
        c = sqlite3.connect(DB)
        print("FILES IN DB:", c.execute("SELECT owner_type, name, size FROM files").fetchall())
        print("QUESTIONS IN DB:", c.execute("SELECT COUNT(*) FROM questions").fetchone()[0])
        c.close()
        await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())