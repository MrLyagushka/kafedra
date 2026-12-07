import asyncio, os, time, sqlite3
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000/"
TS = int(time.time())
T_HW = f"История {TS}"
TOP_A, TOP_B = f"Серия A {TS}", f"Серия B {TS}"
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

        # ---- календарь: четыре вида ----
        await pt.click('[data-action="calendar"]')
        await pt.wait_for_timeout(400)
        print("MONTH cells:", await pt.locator(".cal-cell").count())
        await pt.screenshot(path="shots/45-calendar-month.png")
        await pt.click('[data-action="cal-view"][data-v="week"]'); await pt.wait_for_timeout(300)
        print("WEEK cols:", await pt.locator(".cal-daycol").count())
        await pt.screenshot(path="shots/46-calendar-week.png")
        await pt.click('[data-action="cal-view"][data-v="3day"]'); await pt.wait_for_timeout(300)
        print("3DAY cols:", await pt.locator(".cal-daycol").count())
        await pt.screenshot(path="shots/47-calendar-3day.png")
        await pt.click('[data-action="cal-view"][data-v="day"]'); await pt.wait_for_timeout(300)
        print("DAY cols:", await pt.locator(".cal-daycol").count())
        await pt.screenshot(path="shots/48-calendar-day.png")

        # клик по свободному часу -> форма с предзаполненными датой/временем
        await pt.locator('.cal-slot[data-time="08:00"]').first.click()
        await pt.wait_for_timeout(300)
        print("SLOT prefill time:", await pt.input_value("#l-time"))
        await pt.click('[data-action="close-modal"]')

        # ученик: календарь только со своими занятиями, слотов назначения нет
        await ps.click('[data-action="calendar"]'); await ps.wait_for_timeout(400)
        print("STUDENT: no slots:", await ps.locator(".cal-slot").count() == 0,
              "| no student filter:", await ps.locator("#cal-student").count() == 0)

        # ---- серия по дням недели ----
        import datetime
        await pt.click('[data-action="cal-view"][data-v="month"]'); await pt.wait_for_timeout(200)
        await pt.click('.pagehead [data-action="cal-slot"]')
        await pt.wait_for_timeout(300)
        await pt.check("#l-repeat")
        await pt.fill("#l-count", "4")
        start = await pt.input_value("#l-date")
        wd_a = datetime.date.fromisoformat(start).weekday()
        wd_b = (wd_a + 3) % 7
        print("WDPICK prechecked:", await pt.locator(f'.wd-check[data-wd="{wd_a}"]').is_checked())
        await pt.check(f'.wd-check[data-wd="{wd_b}"]')
        await pt.fill(f'.wdrow:has(.wd-check[data-wd="{wd_b}"]) .wd-time', "19:00")
        await pt.fill("#l-topics", f"{TOP_A}\n{TOP_B}")
        await pt.screenshot(path="shots/49-series-builder.png")
        await pt.click('form[data-form="lesson"] button[type="submit"]')
        await pt.wait_for_timeout(700)

        exp, d = [], datetime.date.fromisoformat(start)
        while len(exp) < 4:
            if d.weekday() in (wd_a, wd_b):
                exp.append((d.isoformat(), "17:00" if d.weekday() == wd_a else "19:00",
                            TOP_A if len(exp) % 2 == 0 else TOP_B))
            d += datetime.timedelta(days=1)
        c = sqlite3.connect(DB)
        rows = c.execute("SELECT date, time, topic FROM lessons WHERE topic LIKE ? ORDER BY series_idx", (f"Серия % {TS}",)).fetchall()
        SID = c.execute("SELECT series_id FROM lessons WHERE topic LIKE ? LIMIT 1", (f"Серия % {TS}",)).fetchone()[0]
        c.close()
        print("SERIES rows:", rows)
        print("SERIES weekdays ok:", rows == exp)

        # ---- редактирование всей цепочки со 2-го занятия ----
        await pt.locator(".cal-chip", has_text=TOP_B).first.click()
        await pt.wait_for_timeout(300)
        print("LESSON modal + series badge:", await pt.locator("#modalroot .status", has_text="серия: 2 из 4").count() == 1)
        await pt.locator('#modalroot [data-action="edit-lesson"]').click()
        await pt.wait_for_timeout(300)
        await pt.select_option("#le-scope", "chain")
        await pt.fill("#le-time", "20:00")
        await pt.fill("#le-topic", f"Правка {TS}")
        await pt.screenshot(path="shots/52-lesson-edit-chain.png")
        await pt.click('form[data-form="lesson-edit"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        c = sqlite3.connect(DB)
        chain = c.execute("SELECT series_idx, date, time, topic FROM lessons WHERE series_id=? ORDER BY series_idx", (SID,)).fetchall()
        c.close()
        print("CHAIN after edit:", chain)
        ok_chain = (chain[0][2] == "17:00" and chain[0][3] == TOP_A
                    and all(r[2] == ("20:00" if r[0] % 2 == 1 else "18:00") and r[3] == f"Правка {TS}" for r in chain[1:]))
        print("CHAIN shift ok:", ok_chain)

        # ---- редактирование только одного занятия ----
        await pt.locator(".cal-chip", has_text=TOP_A).first.click()
        await pt.wait_for_timeout(300)
        await pt.locator('#modalroot [data-action="edit-lesson"]').click()
        await pt.wait_for_timeout(300)
        await pt.select_option("#le-scope", "one")
        await pt.fill("#le-topic", f"Одиночная {TS}")
        await pt.click('form[data-form="lesson-edit"] button[type="submit"]')
        await pt.wait_for_timeout(700)
        c = sqlite3.connect(DB)
        single = c.execute("SELECT series_idx, topic FROM lessons WHERE series_id=? ORDER BY series_idx", (SID,)).fetchall()
        c.close()
        print("SINGLE edit ok:", single[0][1] == f"Одиночная {TS}" and all(r[1] == f"Правка {TS}" for r in single[1:]))

        # занятие отменяется из модалки
        await pt.locator(".cal-chip", has_text=f"Правка {TS}").last.click()
        await pt.wait_for_timeout(300)
        await pt.locator('#modalroot [data-action="del-lesson"]').click()
        await pt.wait_for_timeout(600)
        c = sqlite3.connect(DB)
        left = c.execute("SELECT COUNT(*) FROM lessons WHERE series_id=?", (SID,)).fetchone()[0]
        c.close()
        print("LESSON deleted via modal:", left == 3)

        # ---- история попыток ----
        await pt.click('[data-action="dash"]')
        await pt.click('[data-action="open-course"]')
        await pt.click('[data-action="tab"][data-tab="hw"]')
        await pt.click('[data-action="new-hw"]')
        await pt.fill("#h-title", T_HW)
        await pt.fill("#h-desc", "Ответьте текстом.")
        await pt.select_option("#h-edit", "always")
        await pt.click('form[data-form="hw"] button[type="submit"]')
        await pt.wait_for_timeout(600)

        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        await ps.click('[data-action="dash"]')
        await ps.click('[data-action="open-course"]')
        await ps.click('[data-action="tab"][data-tab="hw"]')

        async def submit(text):
            await ps.locator(".row", has_text=T_HW).locator('[data-action="submit-hw"]').click()
            await ps.wait_for_timeout(300)
            await ps.fill("#s-text", text)
            await ps.click('form[data-form="submission"] button[type="submit"]')
            await ps.wait_for_timeout(600)

        await submit("Попытка один")
        await submit("Попытка два")

        # репетитор оценивает вторую попытку
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        await pt.locator(".row", has_text=T_HW).locator('[data-action="open-hw"]').click()
        await pt.wait_for_timeout(300)
        await pt.select_option('form[data-form="grade"] select[name="grade"]', "5")
        await pt.click('form[data-form="grade"] button[type="submit"]')
        await pt.wait_for_timeout(500)
        await pt.click('[data-action="close-modal"]')

        # ученик меняет ответ после оценки (always) -> третья попытка
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        await submit("Попытка три")

        # ученик видит историю в форме изменения
        await ps.locator(".row", has_text=T_HW).locator('[data-action="submit-hw"]').click()
        await ps.wait_for_timeout(300)
        print("STUDENT history btn:", await ps.locator('[data-action="toggle-history"]', has_text="История ответов (3)").count() == 1)
        await ps.click('[data-action="toggle-history"]'); await ps.wait_for_timeout(300)
        print("STUDENT attempts:", await ps.locator("#modalroot .subcard", has_text="Попытка ").count())
        await ps.screenshot(path="shots/50-student-history.png")
        await ps.click('[data-action="close-modal"]')

        # репетитор видит все три попытки с оценкой второй
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        await pt.locator(".row", has_text=T_HW).locator('[data-action="open-hw"]').click()
        await pt.wait_for_timeout(300)
        await pt.click('[data-action="toggle-history"]'); await pt.wait_for_timeout(300)
        texts = [await pt.locator("#modalroot .answer").nth(i).inner_text() for i in range(await pt.locator("#modalroot .answer").count())]
        print("TUTOR answers:", texts)
        print("TUTOR history ok:", all(t in texts for t in ("Попытка один", "Попытка два", "Попытка три")))
        print("TUTOR replaced badge:", await pt.locator("#modalroot .status", has_text="заменена").count() == 1)
        print("TUTOR graded attempt:", await pt.locator("#modalroot .gradechip", has_text="5 / 5").count() >= 1)
        await pt.screenshot(path="shots/51-tutor-history.png")
        await pt.click('[data-action="close-modal"]')

        c = sqlite3.connect(DB)
        print("VERSIONS:", c.execute("SELECT v.idx, v.text, v.grade FROM submission_versions v JOIN submissions s ON s.id=v.sub_id JOIN homeworks h ON h.id=s.hw_id WHERE h.title=? ORDER BY v.idx", (T_HW,)).fetchall())
        # уборка только своих тестовых записей
        hid = c.execute("SELECT id FROM homeworks WHERE title=?", (T_HW,)).fetchone()[0]
        subs = [r[0] for r in c.execute("SELECT id FROM submissions WHERE hw_id=?", (hid,))]
        for sid in subs:
            c.execute("DELETE FROM submission_versions WHERE sub_id=?", (sid,))
            c.execute("DELETE FROM files WHERE owner_type='submission' AND owner_id=?", (sid,))
        c.execute("DELETE FROM submissions WHERE hw_id=?", (hid,))
        c.execute("DELETE FROM files WHERE owner_type='hw' AND owner_id=?", (hid,))
        c.execute("DELETE FROM notifications WHERE link LIKE ?", ('%"hwId": "' + hid + '"%',))
        c.execute("DELETE FROM homeworks WHERE id=?", (hid,))
        c.execute("DELETE FROM notifications WHERE text LIKE ?", (f"%{TS}%",))
        c.execute("DELETE FROM notifications WHERE text LIKE 'Назначена серия из%'")
        c.execute("DELETE FROM notifications WHERE text LIKE 'Серия занятий%изменена%'")
        c.execute("DELETE FROM lessons WHERE series_id=?", (SID,))
        c.commit()
        print("CLEANUP: hw+versions removed, lessons left:", c.execute("SELECT COUNT(*) FROM lessons WHERE series_id=?", (SID,)).fetchone()[0])
        c.close()
        await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())
