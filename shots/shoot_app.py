import asyncio, pathlib
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "shots"
URL = (ROOT / "index.html").as_uri()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errors = []
        # desktop landing
        pg = await b.new_page(viewport={"width":1440,"height":900})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        await pg.goto(URL)
        await pg.wait_for_timeout(3500)
        await pg.mouse.move(900, 620)
        await pg.wait_for_timeout(900)
        await pg.screenshot(path=str(OUT/"01-landing-desktop.png"))
        # tutor demo
        await pg.click('[data-action="go-auth"][data-tab="login"]')
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(OUT/"02-auth.png"))
        await pg.click('[data-action="demo"][data-role="tutor"]')
        await pg.wait_for_timeout(600)
        await pg.screenshot(path=str(OUT/"03-tutor-dash.png"))
        await pg.click('[data-action="open-course"]')
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(OUT/"04-course-students.png"))
        await pg.click('[data-action="tab"][data-tab="schedule"]')
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(OUT/"05-course-schedule.png"))
        await pg.click('[data-action="new-lesson"]')
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(OUT/"06-lesson-modal.png"))
        await pg.click('[data-action="close-modal"]')
        await pg.click('[data-action="tab"][data-tab="hw"]')
        await pg.wait_for_timeout(300)
        await pg.locator(".row", has_text="Вариант №7").locator('[data-action="open-hw"]').click()
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(OUT/"07-hw-review.png"))
        # grade the submission
        await pg.select_option('form[data-form="grade"] select[name="grade"]', "5")
        await pg.fill('form[data-form="grade"] input[name="comment"]', "Отличная работа! Проверь оформление задания 12.")
        await pg.click('form[data-form="grade"] button[type="submit"]')
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=str(OUT/"08-hw-graded.png"))
        await pg.click('[data-action="close-modal"]')
        # bell
        await pg.click('[data-action="bell"]')
        await pg.wait_for_timeout(300)
        await pg.screenshot(path=str(OUT/"09-bell.png"))
        await pg.click('[data-action="bell"]')
        # logout -> student demo
        await pg.click('[data-action="logout"]')
        await pg.wait_for_timeout(300)
        await pg.click('[data-action="go-auth"][data-tab="login"]')
        await pg.click('[data-action="demo"][data-role="student"]')
        await pg.wait_for_timeout(500)
        await pg.screenshot(path=str(OUT/"10-student-dash.png"))
        await pg.click('[data-action="open-course"]')
        await pg.wait_for_timeout(300)
        await pg.click('[data-action="tab"][data-tab="hw"]')
        await pg.wait_for_timeout(300)
        await pg.screenshot(path=str(OUT/"11-student-hw.png"))
        # mobile landing
        pm = await b.new_page(viewport={"width":390,"height":844})
        await pm.goto(URL)
        await pm.wait_for_timeout(3500)
        await pm.screenshot(path=str(OUT/"12-landing-mobile.png"))
        await pm.click('[data-action="go-auth"][data-tab="login"]')
        await pm.click('[data-action="demo"][data-role="student"]')
        await pm.wait_for_timeout(500)
        await pm.screenshot(path=str(OUT/"13-student-mobile.png"))
        await b.close()
        print("ERRORS:" if errors else "NO JS ERRORS")
        for e in errors[:20]: print(" -", e)

asyncio.run(main())