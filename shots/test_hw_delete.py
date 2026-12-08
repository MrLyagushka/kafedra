import asyncio, datetime, os, time, sqlite3
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8000/"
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


async def delete_via_modal(pt, hid):
    await pt.click(f'[data-action="open-hw"][data-id="{hid}"]'); await pt.wait_for_timeout(300)
    await pt.click(f'[data-action="hw-delete"][data-id="{hid}"]'); await pt.wait_for_timeout(600)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errs = []
        pt = await (await b.new_context(viewport={"width": 1440, "height": 900})).new_page()
        ps = await (await b.new_context(viewport={"width": 1440, "height": 900})).new_page()
        pt.on("pageerror", lambda e: errs.append(str(e)))
        ps.on("pageerror", lambda e: errs.append(str(e)))
        pt.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await login(pt, "tutor"); await login(ps, "student")
        await open_hw_tab(pt); await open_hw_tab(ps)
        cid = (await api(pt, "GET", "/api/state"))["j"]["db"]["courses"][0]["id"]
        sid = (await api(ps, "GET", "/api/state"))["j"]["me"]["id"]
        made_lesson = []
        c = sqlite3.connect(DB)

        # 1. Индивидуальное ДЗ со сдачей: удаление через модалку
        r = await api(pt, "POST", "/api/homeworks", {"courseId": cid, "title": f"Удаляемое {TS}", "desc": "Будет удалено.", "due": FUTURE, "kind": "test", "studentId": sid, "questions": [{"text": "2+2 = ?", "qtype": "input", "correct": "4"}]})
        hid = r["j"]["id"]
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        await ps.click(f'[data-action="submit-hw"][data-id="{hid}"]'); await ps.wait_for_timeout(300)
        await ps.fill('input[data-q]', "4")
        await ps.click('form[data-form="submission"] button[type="submit"]'); await ps.wait_for_timeout(600)
        await delete_via_modal(pt, hid)
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        print("DELETE: tutor row gone:", await pt.locator(f'[data-action="open-hw"][data-id="{hid}"]').count() == 0)
        print("DELETE: student row gone:", await ps.locator(f'[data-action="submit-hw"][data-id="{hid}"]').count() == 0)
        left = {}
        for t, q in [("questions", "hw_id"), ("submissions", "hw_id"), ("hw_students", "hw_id")]:
            left[t] = c.execute(f"SELECT COUNT(*) FROM {t} WHERE {q}=?", (hid,)).fetchone()[0]
        left["versions"] = c.execute("SELECT COUNT(*) FROM submission_versions WHERE sub_id NOT IN (SELECT id FROM submissions)").fetchone()[0]
        left["hw"] = c.execute("SELECT COUNT(*) FROM homeworks WHERE id=?", (hid,)).fetchone()[0]
        print("CASCADE: all related rows gone:", all(v == 0 for v in left.values()), left)
        n = c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE ?", (sid, "%удалено репетитором%")).fetchone()[0]
        print("NOTIFY: student got deletion notice:", n == 1)

        # 2. Черновик «Никому»: удаляется, ученик не уведомляется
        r = await api(pt, "POST", "/api/homeworks", {"courseId": cid, "title": f"Черновик-удал {TS}", "desc": "Черновик.", "due": FUTURE, "kind": "text", "studentId": "none"})
        dhid = r["j"]["id"]
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        await delete_via_modal(pt, dhid)
        n2 = c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE ?", (sid, "%удалено репетитором%")).fetchone()[0]
        print("DRAFT: gone, no student notice:", c.execute("SELECT COUNT(*) FROM homeworks WHERE id=?", (dhid,)).fetchone()[0] == 0 and n2 == n)

        # 3. ДЗ к уроку: удаление не трогает урок
        lr = await api(pt, "POST", "/api/lessons", {"courseId": cid, "studentIds": [sid], "date": PAST, "time": "10:00", "duration": 60, "topic": f"Урок-цел {TS}"})
        lid = lr["j"]["id"]; made_lesson.append(lid)
        r = await api(pt, "POST", "/api/homeworks", {"courseId": cid, "title": f"К уроку-удал {TS}", "desc": "Выдастся и удалится.", "due": FUTURE, "kind": "text", "studentId": "none"})
        lhw = r["j"]["id"]
        await api(pt, "POST", "/api/homework-lesson", {"hwId": lhw, "lessonId": lid})
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(500)
        issued = c.execute("SELECT COUNT(*) FROM hw_students WHERE hw_id=?", (lhw,)).fetchone()[0]
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)
        await delete_via_modal(pt, lhw)
        lok = c.execute("SELECT COUNT(*) FROM lessons WHERE id=?", (lid,)).fetchone()[0]
        lsk = c.execute("SELECT COUNT(*) FROM lesson_students WHERE lesson_id=?", (lid,)).fetchone()[0]
        print("LESSON: hw auto-issued then deleted, lesson intact:", issued == 1 and lok == 1 and lsk == 1)

        await pt.screenshot(path="shots/47-hw-delete.png")
        # уборка: уведомления курса и тестовый урок
        for lid in made_lesson:
            c.execute("DELETE FROM files WHERE owner_type='lesson' AND owner_id=?", (lid,))
            c.execute("DELETE FROM lesson_students WHERE lesson_id=?", (lid,))
            c.execute("DELETE FROM lessons WHERE id=?", (lid,))
        c.execute("DELETE FROM notifications WHERE link LIKE ?", ('%"courseId": "' + cid + '"%',))
        c.commit()
        left_hw = c.execute("SELECT COUNT(*) FROM homeworks WHERE title LIKE ?", (f"%{TS}%",)).fetchone()[0]
        print("CLEANUP: hw removed:", left_hw == 0)
        c.close(); await b.close()
        print("JS ERRORS:", errs or "none")

asyncio.run(main())