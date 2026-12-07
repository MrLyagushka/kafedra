import asyncio, os, time
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000/"
TS = int(time.time())
T_ALWAYS = f"ДЗ всегда {TS}"
T_NEVER = f"ДЗ запрет {TS}"
T_UNTIL = f"ДЗ до оценки {TS}"
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")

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
        await pt.click('[data-action="open-course"]')
        await pt.click('[data-action="tab"][data-tab="hw"]')

        async def make_hw(title, mode):
            await pt.click('[data-action="new-hw"]')
            await pt.fill('#h-title', title)
            await pt.fill('#h-desc', 'Ответьте текстом.')
            await pt.select_option('#h-edit', mode)
            await pt.click('form[data-form="hw"] button[type="submit"]')
            await pt.wait_for_timeout(600)

        await make_hw(T_ALWAYS, "always")
        await make_hw(T_NEVER, "never")
        await make_hw(T_UNTIL, "until_grade")

        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        await ps.click('[data-action="open-course"]')
        await ps.click('[data-action="tab"][data-tab="hw"]')

        async def submit(title, text):
            await ps.locator(".row", has_text=title).locator('[data-action="submit-hw"]').click()
            await ps.wait_for_timeout(300)
            await ps.fill('#s-text', text)
            await ps.click('form[data-form="submission"] button[type="submit"]')
            await ps.wait_for_timeout(600)

        await submit(T_ALWAYS, "Ответ v1")
        await submit(T_NEVER, "Ответ один")
        await submit(T_UNTIL, "Ответ v1")

        # never: кнопки изменения нет
        never_btn = await ps.locator(".row", has_text=T_NEVER).locator('[data-action="submit-hw"]').count()
        print("NEVER: edit button hidden:", never_btn == 0)

        # until_grade: правка до оценки проходит
        await submit(T_UNTIL, "Ответ v2")
        print("UNTIL: edited before grade:", await ps.locator(".row", has_text=T_UNTIL).locator(".status", has_text="изменён").count() == 1)

        # репетитор оценивает always и until
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        for title in (T_ALWAYS, T_UNTIL):
            await pt.locator(".row", has_text=title).locator('[data-action="open-hw"]').click()
            await pt.wait_for_timeout(300)
            await pt.select_option('form[data-form="grade"] select[name="grade"]', "5")
            await pt.click('form[data-form="grade"] button[type="submit"]')
            await pt.wait_for_timeout(500)
            await pt.click('[data-action="close-modal"]')
            await pt.wait_for_timeout(200)

        # until_grade после оценки: кнопки нет
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        until_btn = await ps.locator(".row", has_text=T_UNTIL).locator('[data-action="submit-hw"]').count()
        print("UNTIL: edit locked after grade:", until_btn == 0)

        # always после оценки: правка есть, предупреждение о сбросе
        await ps.locator(".row", has_text=T_ALWAYS).locator('[data-action="submit-hw"]').click()
        await ps.wait_for_timeout(300)
        warn = await ps.locator('#modalroot .notif-banner', has_text="оценка сбросится").count()
        print("ALWAYS: reset warning shown:", warn == 1)
        await ps.fill('#s-text', "Ответ v2 исправленный")
        await ps.screenshot(path="shots/43-edit-after-grade.png")
        await ps.click('form[data-form="submission"] button[type="submit"]')
        await ps.wait_for_timeout(600)
        print("ALWAYS: back to review:", await ps.locator(".row", has_text=T_ALWAYS).locator(".status", has_text="На проверке · изменён").count() == 1)

        # репетитор видит изменённый ответ и бейдж
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        marker = await pt.locator(".row", has_text=T_ALWAYS).locator("text=есть изменённые ответы").count()
        await pt.locator(".row", has_text=T_ALWAYS).locator('[data-action="open-hw"]').click()
        await pt.wait_for_timeout(300)
        new_text = await pt.locator(".answer", has_text="Ответ v2 исправленный").count()
        badge = await pt.locator(".status", has_text="изменён 1 раз").count()
        print("TUTOR: marker/new text/badge:", marker == 1, new_text == 1, badge == 1)
        await pt.screenshot(path="shots/44-tutor-edited.png")
        await pt.click('[data-action="close-modal"]')

        import sqlite3
        c = sqlite3.connect(DB)
        print("EDITS:", c.execute("SELECT h.title, s.edits, s.grade FROM submissions s JOIN homeworks h ON h.id=s.hw_id WHERE h.title LIKE ?", (f"ДЗ % {TS}",)).fetchall())
        c.close()
        await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())