import asyncio, os, time, sqlite3
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000/"
TS = int(time.time())
T_NAME, S_NAME, T2_NAME = "Анна Связева", "Пётр Связев", "Олег Пустов"
T_EMAIL, S_EMAIL, T2_EMAIL = f"link-tutor-{TS}@test.ru", f"link-student-{TS}@test.ru", f"link-tutor2-{TS}@test.ru"
C_TITLE, C2_TITLE = f"Курс привязки {TS}", f"Курс без учеников {TS}"
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")

async def register(pg, name, email, student=False):
    await pg.click('[data-action="go-auth"][data-tab="register"]')
    if student:
        await pg.click('[data-action="auth-role"][data-role="student"]')
    await pg.fill('#f-name', name)
    await pg.fill('#f-email', email)
    await pg.fill('#f-pass', 'test12345')
    await pg.click('form[data-form="register"] button[type="submit"]')
    await pg.wait_for_timeout(700)

async def make_course(pg, title):
    await pg.click('[data-action="dash"]')
    await pg.click('[data-action="new-course"]')
    await pg.fill('#c-title', title)
    await pg.select_option('#c-subject', 'Физика')
    await pg.fill('#c-desc', 'Тест привязки учеников.')
    await pg.click('form[data-form="course"] button[type="submit"]')
    await pg.wait_for_timeout(700)

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errs = []
        # независимые контексты = разные браузеры/профили
        pt = await (await b.new_context(viewport={"width":1440,"height":900})).new_page()
        ps = await (await b.new_context(viewport={"width":1440,"height":900})).new_page()
        pt2 = await (await b.new_context(viewport={"width":1440,"height":900})).new_page()
        for pg in (pt, ps, pt2):
            pg.on("pageerror", lambda e: errs.append(str(e)))
        await pt.goto(URL); await ps.goto(URL); await pt2.goto(URL)
        await pt.wait_for_timeout(1200)

        # репетитор: регистрация + код репетитора из вкладки «Ученики»
        await register(pt, T_NAME, T_EMAIL)
        await pt.click('[data-action="students"]')
        await pt.wait_for_timeout(400)
        tutor_code = (await pt.inner_text('.codepill')).split()[0]
        print("TUTOR CODE:", tutor_code)
        print("TUTOR EMPTY STUDENTS:", await pt.locator(".empty", has_text="Учеников пока нет").count() == 1)

        # ученик: регистрация в ДРУГОМ браузере + привязка по коду репетитора
        await register(ps, S_NAME, S_EMAIL, student=True)
        await ps.fill('#join-code', tutor_code)
        await ps.click('form[data-form="join"] button[type="submit"]')
        await ps.wait_for_timeout(700)
        print("STUDENT LINK TOAST:", await ps.locator(".toast", has_text="Вы привязаны к репетитору").count() >= 1)
        print("STUDENT TUTOR CHIP:", await ps.locator(".tutor-chips", has_text=T_NAME).count() == 1)
        await ps.screenshot(path="shots/54-student-linked.png")

        # репетитор видит привязанного ученика (поллинг 15с, форсируем refresh)
        await pt.evaluate("refresh()")
        await pt.wait_for_timeout(400)
        print("TUTOR SEES LINKED STUDENT:", await pt.locator(".row .t", has_text=S_NAME).count() == 1)
        print("TUTOR LINK DATE LINE:", await pt.locator(".row .d", has_text="привязан с").count() == 1)
        await pt.screenshot(path="shots/53-tutor-students.png")

        # репетитор создаёт курс и назначает его привязанному ученику
        await make_course(pt, C_TITLE)
        print("ADD BUTTON ENABLED:", await pt.locator('[data-action="add-student"]').is_enabled())
        await pt.click('[data-action="add-student"]')
        await pt.wait_for_timeout(300)
        opts = await pt.locator('form[data-form="add-student"] select[name="studentId"] option').all_inner_texts()
        print("CANDIDATE OPTIONS:", opts)
        await pt.screenshot(path="shots/55-add-student-modal.png")
        await pt.select_option('form[data-form="add-student"] select[name="studentId"]', index=0)
        await pt.click('form[data-form="add-student"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        print("STUDENT IN COURSE:", await pt.locator(".row .t", has_text=S_NAME).count() == 1)
        print("ADD DISABLED AFTER ASSIGN:", await pt.locator('[data-action="add-student"]').is_disabled())
        print("ALL-ASSIGNED HINT:", await pt.locator("text=Все привязанные ученики уже в курсе.").count() == 1)

        # у ученика курс появился без ввода кода курса
        await ps.evaluate("refresh()")
        await ps.wait_for_timeout(400)
        print("STUDENT SEES ASSIGNED COURSE:", await ps.locator(".card h3", has_text=C_TITLE).count() == 1)

        # отдельный кейс: свежий репетитор без привязанных учеников
        await register(pt2, T2_NAME, T2_EMAIL)
        await make_course(pt2, C2_TITLE)
        print("FRESH TUTOR ADD DISABLED:", await pt2.locator('[data-action="add-student"]').is_disabled())
        print("FRESH TUTOR HINT:", await pt2.locator("text=Нет привязанных учеников").count() == 1)

        # уборка только своих тестовых записей
        c = sqlite3.connect(DB)
        uids = [r[0] for r in c.execute("SELECT id FROM users WHERE email IN (?,?,?)", (T_EMAIL, S_EMAIL, T2_EMAIL))]
        if uids:
            ph = ",".join("?" * len(uids))
            cids = [r[0] for r in c.execute(f"SELECT id FROM courses WHERE tutor_id IN ({ph})", uids)]
            if cids:
                cph = ",".join("?" * len(cids))
                c.execute(f"DELETE FROM enrollments WHERE course_id IN ({cph})", cids)
                c.execute(f"DELETE FROM lessons WHERE course_id IN ({cph})", cids)
                c.execute(f"DELETE FROM homeworks WHERE course_id IN ({cph})", cids)
                c.execute(f"DELETE FROM courses WHERE id IN ({cph})", cids)
            c.execute(f"DELETE FROM teacher_links WHERE tutor_id IN ({ph}) OR student_id IN ({ph})", uids + uids)
            c.execute(f"DELETE FROM notifications WHERE user_id IN ({ph})", uids)
            c.execute(f"DELETE FROM sessions WHERE user_id IN ({ph})", uids)
            c.execute(f"DELETE FROM users WHERE id IN ({ph})", uids)
            c.commit()
        print("CLEANUP: test users left:", c.execute("SELECT COUNT(*) FROM users WHERE email IN (?,?,?)", (T_EMAIL, S_EMAIL, T2_EMAIL)).fetchone()[0])
        c.close()
        await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())
