import asyncio, datetime, json, os, time, sqlite3
from playwright.async_api import async_playwright

URL = os.environ.get("KAFEDRA_URL_TEST") or "http://127.0.0.1:8000/"
TS = int(time.time())
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")
FUTURE = (datetime.date.today() + datetime.timedelta(days=3)).isoformat() + "T20:00"
PAST = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()


async def api(page, method, path, body=None):
    return await page.evaluate("""async ([m, p, b]) => {
        const tok = localStorage.getItem('kafedra.token.v1');
        const r = await fetch(p, { method: m, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + tok }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, j: await r.json().catch(() => null) };
    }""", [method, path, body])


async def login(page, role):
    await page.goto(URL); await page.wait_for_timeout(1200)
    await page.click('[data-action="go-auth"][data-tab="login"]')
    await page.click(f'[data-action="demo"][data-role="{role}"]')
    await page.wait_for_timeout(600)


async def open_hw_tab(page):
    await page.click('[data-action="open-course"]')
    await page.click('[data-action="tab"][data-tab="hw"]')
    await page.wait_for_timeout(300)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        errs = []
        pt = await (await b.new_context(viewport={"width": 1440, "height": 900})).new_page()
        ps = await (await b.new_context(viewport={"width": 1440, "height": 900})).new_page()
        pt.on("pageerror", lambda e: errs.append(str(e)))
        ps.on("pageerror", lambda e: errs.append(str(e)))
        await login(pt, "tutor"); await login(ps, "student")
        await open_hw_tab(ps)
        cid = (await api(pt, "GET", "/api/state"))["j"]["db"]["courses"][0]["id"]
        sid = (await api(ps, "GET", "/api/state"))["j"]["me"]["id"]
        made_hw, made_lesson = [], []

        # 1. ФОРМУЛА: тест с correct=14mn, ученик вводит 14nm -> верно
        r = await api(pt, "POST", "/api/homeworks", {"courseId": cid, "title": f"Формула {TS}", "desc": "Упростите выражение.", "due": FUTURE, "kind": "test", "studentId": sid, "questions": [{"text": "14·m·n = ?", "qtype": "input", "correct": "14mn"}]})
        hid = r["j"]["id"]; made_hw.append(hid)
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        await ps.click(f'[data-action="submit-hw"][data-id="{hid}"]'); await ps.wait_for_timeout(300)
        await ps.fill('input[data-q]', "14nm")
        await ps.click('form[data-form="submission"] button[type="submit"]'); await ps.wait_for_timeout(600)
        await ps.click(f'[data-action="submit-hw"][data-id="{hid}"]'); await ps.wait_for_timeout(300)
        print("FORMULA: 14nm accepted as 14mn:", await ps.locator(".qbadge", has_text="верно").count() == 1)
        await ps.click('[data-action="close-modal"]'); await ps.wait_for_timeout(200)

        # 2. НИКОМУ: создание через форму, ученик не видит, репетитор видит
        await open_hw_tab(pt)
        await pt.click('[data-action="new-hw"]'); await pt.wait_for_timeout(300)
        print("NONE: option present:", await pt.locator('#h-for option[value="none"]').count() == 1)
        await pt.fill('#h-title', f"Черновик {TS}")
        await pt.fill('#h-desc', "Текст черновика.")
        await pt.select_option('#h-for', "none")
        await pt.click('form[data-form="hw"] button[type="submit"]'); await pt.wait_for_timeout(600)
        nhw = (await api(pt, "GET", "/api/state"))["j"]["db"]["homeworks"]
        draft = next((h for h in nhw if h["title"] == f"Черновик {TS}"), None)
        print("NONE: created as draft:", bool(draft) and draft["studentId"] == "none")
        if draft: made_hw.append(draft["id"])
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        print("NONE: hidden from student:", await ps.locator(f'[data-action="submit-hw"][data-id="{draft["id"]}"]').count() == 0)

        # 3. ПЕРЕНАЗНАЧЕНИЕ через модалку просмотра (чекбоксы получателей)
        await pt.click(f'[data-action="open-hw"][data-id="{draft["id"]}"]'); await pt.wait_for_timeout(300)
        await pt.locator('form[data-form="hw-assign"] .wdrow', has_text="Иван Петров").locator('input[type="checkbox"]').check()
        await pt.click('[data-action="hw-assign"]'); await pt.wait_for_timeout(600)
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        print("REASSIGN: student now sees:", await ps.locator(f'[data-action="submit-hw"][data-id="{draft["id"]}"]').count() == 1)
        await pt.click('[data-action="close-modal"]'); await pt.wait_for_timeout(200)

        # 4. ПРИВЯЗКА К УРОКУ + авто-выдача при старте (урок в прошлом)
        lr = await api(pt, "POST", "/api/lessons", {"courseId": cid, "studentIds": [sid], "date": PAST, "time": "10:00", "duration": 60, "topic": f"Урок {TS}"})
        lid = lr["j"]["id"]; made_lesson.append(lid)
        hr = await api(pt, "POST", "/api/homeworks", {"courseId": cid, "title": f"К уроку {TS}", "desc": "Выдастся при старте урока.", "due": FUTURE, "kind": "text", "studentId": "none"})
        lhw = hr["j"]["id"]; made_hw.append(lhw)
        await api(pt, "POST", "/api/homework-lesson", {"hwId": lhw, "lessonId": lid})
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(500)  # /api/state запускает run_lesson_hw
        print("LESSON: auto-issued to student:", await ps.locator(f'[data-action="submit-hw"][data-id="{lhw}"]').count() == 1)
        st = (await api(pt, "GET", "/api/state"))["j"]["db"]["homeworks"]
        lh = next((h for h in st if h["id"] == lhw), None)
        print("LESSON: studentIds+lessonId set:", bool(lh) and lh["studentIds"] == [sid] and lh["lessonId"] == lid)

        await pt.screenshot(path="shots/46-hw-none-lesson.png")
        # уборка
        c = sqlite3.connect(DB)
        for hid in made_hw:
            for (s,) in c.execute("SELECT id FROM submissions WHERE hw_id=?", (hid,)).fetchall():
                c.execute("DELETE FROM submission_versions WHERE sub_id=?", (s,))
                c.execute("DELETE FROM files WHERE owner_type='submission' AND owner_id=?", (s,))
            c.execute("DELETE FROM submissions WHERE hw_id=?", (hid,))
            c.execute("DELETE FROM questions WHERE hw_id=?", (hid,))
            c.execute("DELETE FROM hw_students WHERE hw_id=?", (hid,))
            c.execute("DELETE FROM files WHERE owner_type IN ('hw','question') AND owner_id IN (SELECT id FROM questions WHERE hw_id=?)", (hid,))
            c.execute("DELETE FROM files WHERE owner_type='hw' AND owner_id=?", (hid,))
            c.execute("DELETE FROM notifications WHERE link LIKE ?", ('%"hwId": "' + hid + '"%',))
            c.execute("DELETE FROM homeworks WHERE id=?", (hid,))
        for lid in made_lesson:
            c.execute("DELETE FROM files WHERE owner_type='lesson' AND owner_id=?", (lid,))
            c.execute("DELETE FROM lesson_students WHERE lesson_id=?", (lid,))
            c.execute("DELETE FROM notifications WHERE link LIKE ?", ('%"courseId": "' + cid + '"%',))
            c.execute("DELETE FROM lessons WHERE id=?", (lid,))
        c.commit()
        left = c.execute("SELECT COUNT(*) FROM homeworks WHERE title LIKE ?", (f"%{TS}%",)).fetchone()[0]
        print("CLEANUP: hw removed:", left == 0)
        c.close(); await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())
