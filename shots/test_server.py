import asyncio
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000/"

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errs = []
        # независимые контексты = разные браузеры/профили
        ctx_t = await b.new_context(viewport={"width":1440,"height":900})
        ctx_s = await b.new_context(viewport={"width":1440,"height":900})
        pt = await ctx_t.new_page(); ps = await ctx_s.new_page()
        for pg in (pt, ps):
            pg.on("pageerror", lambda e: errs.append(str(e)))
        await pt.goto(URL); await ps.goto(URL)
        await pt.wait_for_timeout(1500)

        # репетитор: регистрация + создание курса
        await pt.click('[data-action="go-auth"][data-tab="register"]')
        await pt.fill('#f-name', 'Мария Волкова')
        await pt.fill('#f-email', 'maria@test.ru')
        await pt.fill('#f-pass', 'test12345')
        await pt.click('form[data-form="register"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        await pt.click('[data-action="new-course"]')
        await pt.fill('#c-title', 'Физика ОГЭ')
        await pt.select_option('#c-subject', 'Физика')
        await pt.fill('#c-desc', 'Подготовка к ОГЭ по физике.')
        await pt.click('form[data-form="course"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        code = (await pt.inner_text('.codepill')).split()[0]
        print("COURSE CODE:", code)
        await pt.screenshot(path="shots/20-tutor-new-course.png")

        # ученик: регистрация в ДРУГОМ браузере + подключение по коду
        await ps.click('[data-action="go-auth"][data-tab="register"]')
        await ps.click('[data-action="auth-role"][data-role="student"]')
        await ps.fill('#f-name', 'Пётр Смирнов')
        await ps.fill('#f-email', 'petr@test.ru')
        await ps.fill('#f-pass', 'test12345')
        await ps.click('form[data-form="register"] button[type="submit"]')
        await ps.wait_for_timeout(700)
        await ps.fill('#join-code', code)
        await ps.click('form[data-form="join"] button[type="submit"]')
        await ps.wait_for_timeout(700)
        joined = await ps.locator(".card h3", has_text="Физика ОГЭ").count()
        print("STUDENT JOINED CROSS-BROWSER:", bool(joined))
        await ps.screenshot(path="shots/21-student-joined.png")

        # репетитор видит ученика (обновление без перезагрузки — поллинг 15с, форсируем refresh)
        await pt.evaluate("refresh()")
        await pt.wait_for_timeout(400)
        await pt.click('[data-action="tab"][data-tab="students"]')
        await pt.wait_for_timeout(300)
        sees = await pt.locator(".row .t", has_text="Пётр Смирнов").count()
        print("TUTOR SEES STUDENT:", bool(sees))

        # занятие ученику
        await pt.click('[data-action="new-lesson"]')
        await pt.fill('#l-topic', 'Законы Ньютона')
        await pt.click('form[data-form="lesson"] button[type="submit"]')
        await pt.wait_for_timeout(600)
        # ДЗ
        await pt.click('[data-action="tab"][data-tab="hw"]')
        await pt.click('[data-action="new-hw"]')
        await pt.fill('#h-title', 'Задачи на второй закон')
        await pt.fill('#h-desc', 'Решите 5 задач на F=ma.')
        await pt.click('form[data-form="hw"] button[type="submit"]')
        await pt.wait_for_timeout(600)

        # ученик получает занятие и ДЗ
        await ps.evaluate("refresh()")
        await ps.wait_for_timeout(400)
        await ps.click('[data-action="open-course"]')
        await ps.wait_for_timeout(300)
        lesson_seen = await ps.locator(".row .t", has_text="Законы Ньютона").count()
        await ps.click('[data-action="tab"][data-tab="hw"]')
        await ps.wait_for_timeout(300)
        hw_seen = await ps.locator(".row .t", has_text="Задачи на второй закон").count()
        print("STUDENT SEES LESSON/HW:", bool(lesson_seen), bool(hw_seen))
        await ps.screenshot(path="shots/22-student-course.png")
        # сдача ответа
        await ps.click('[data-action="submit-hw"]')
        await ps.fill('#s-text', 'Ответ: a = F/m = 2 м/с².')
        await ps.click('form[data-form="submission"] button[type="submit"]')
        await ps.wait_for_timeout(600)

        # репетитор проверяет и ставит оценку
        await pt.evaluate("refresh()")
        await pt.wait_for_timeout(400)
        await pt.locator(".row", has_text="Задачи на второй закон").locator('[data-action="open-hw"]').click()
        await pt.wait_for_timeout(400)
        answer_seen = await pt.locator(".answer", has_text="2 м/с²").count()
        print("TUTOR SEES ANSWER:", bool(answer_seen))
        await pt.select_option('form[data-form="grade"] select[name="grade"]', "5")
        await pt.fill('form[data-form="grade"] input[name="comment"]', 'Верно!')
        await pt.click('form[data-form="grade"] button[type="submit"]')
        await pt.wait_for_timeout(600)
        await pt.screenshot(path="shots/23-tutor-graded.png")
        await pt.click('[data-action="close-modal"]')

        # ученик видит оценку
        await ps.evaluate("refresh()")
        await ps.wait_for_timeout(400)
        graded = await ps.locator(".status", has_text="Оценено: 5").count()
        print("STUDENT SEES GRADE:", bool(graded))
        await ps.screenshot(path="shots/24-student-grade.png")

        # проверка SQLite-файла
        import sqlite3, os
        dbp = os.path.join(os.path.dirname(URL.replace("http://127.0.0.1:8000/", "")) or ".", "kafedra.db")
        dbp = "/home/debian/Документы/Simple/kafedra.db"
        c = sqlite3.connect(dbp)
        for t in ("users","courses","enrollments","lessons","homeworks","submissions","notifications"):
            print("TABLE", t, c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
        c.close()
        await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())