"""UI-проверка: выдача ДЗ нескольким ученикам + свой промт в настройках.

Запуск: живой server.py (KAFEDRA_URL_TEST) + общий KAFEDRA_DB. Демо-репетитор,
демо-ученик + два зарегистрированных ученика подключаются к демо-курсу.
Проверки: «Выбранным ученикам» → чекбоксы, видимость только выбранным,
замена набора в просмотре (уведомление новому), метка «Выбранным: N»,
сохранение/сброс промта и копирование своего промта кнопкой в форме ДЗ.
"""
import asyncio, datetime, os, sqlite3, time
from playwright.async_api import async_playwright

URL = os.environ.get("KAFEDRA_URL_TEST") or "http://127.0.0.1:8000/"
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")
TS = int(time.time())
FUTURE = (datetime.date.today() + datetime.timedelta(days=3)).isoformat() + "T20:00"


async def api(page, method, path, body=None, token=None):
    return await page.evaluate("""async ([m, p, b, t]) => {
        const tok = t || localStorage.getItem('kafedra.token.v1');
        const r = await fetch(p, { method: m, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + tok }, body: b ? JSON.stringify(b) : undefined });
        return { status: r.status, j: await r.json().catch(() => null) };
    }""", [method, path, body, token])


async def login(page, role):
    await page.goto(URL); await page.wait_for_timeout(1200)
    await page.click('[data-action="go-auth"][data-tab="login"]')
    await page.click(f'[data-action="demo"][data-role="{role}"]')
    await page.wait_for_timeout(600)


async def reg_and_join(page, name, code):
    r = await api(page, "POST", "/api/register",
                  {"name": name, "email": f"multi{TS}_{name.split()[1].lower()}@test.ru", "pass": "secret123", "role": "student"})
    tok = r["j"]["token"]
    me = (await api(page, "GET", "/api/state", token=tok))["j"]["me"]
    await api(page, "POST", "/api/join", {"code": code}, token=tok)
    return tok, me["id"]


async def sees_hw(page, tok, hid):
    st = (await api(page, "GET", "/api/state", token=tok))["j"]
    return any(h["id"] == hid for h in st["db"]["homeworks"])


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        errs = []
        ctx_t = await b.new_context(viewport={"width": 1440, "height": 900})
        await ctx_t.grant_permissions(["clipboard-read", "clipboard-write"], origin=URL.rstrip("/"))
        ctx_s = await b.new_context(viewport={"width": 1440, "height": 900})
        pt, ps = await ctx_t.new_page(), await ctx_s.new_page()
        for pg in (pt, ps):
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await login(pt, "tutor"); await login(ps, "student")
        st = (await api(pt, "GET", "/api/state"))["j"]
        cid, code = st["db"]["courses"][0]["id"], st["db"]["courses"][0]["code"]
        sid = (await api(ps, "GET", "/api/state"))["j"]["me"]["id"]
        tok2, sid2 = await reg_and_join(pt, "Пётр Второй", code)
        tok3, sid3 = await reg_and_join(pt, "Мария Третья", code)
        tok1 = await ps.evaluate("localStorage.getItem('kafedra.token.v1')")
        await pt.evaluate("refresh()"); await pt.wait_for_timeout(400)

        # 1. Выдача через форму: «Выбранным ученикам» → чекбоксы
        await pt.click('[data-action="open-course"]')
        await pt.click('[data-action="tab"][data-tab="hw"]')
        await pt.click('[data-action="new-hw"]'); await pt.wait_for_timeout(300)
        await pt.select_option('#h-for', "some"); await pt.wait_for_timeout(200)
        rows = pt.locator('form[data-form="hw"] .wdrow')
        print("MULTI: three student checkboxes:", await rows.count() == 3)
        await rows.filter(has_text="Иван Петров").locator('input').check()
        await rows.filter(has_text="Пётр Второй").locator('input').check()
        await pt.fill('#h-title', f"Мульти {TS}")
        await pt.fill('#h-desc', "Задание для двоих.")
        await pt.click('form[data-form="hw"] button[type="submit"]'); await pt.wait_for_timeout(700)
        hws = (await api(pt, "GET", "/api/state"))["j"]["db"]["homeworks"]
        hw = next((h for h in hws if h["title"] == f"Мульти {TS}"), None)
        hid = hw["id"] if hw else None
        print("MULTI: created with selected set:", bool(hw) and hw["studentIds"] == sorted([sid, sid2]))
        print("MULTI: visibility selected only:",
              await sees_hw(pt, tok1, hid) and await sees_hw(pt, tok2, hid) and not await sees_hw(pt, tok3, hid))
        row_txt = await pt.locator(".row", has_text=f"Мульти {TS}").inner_text()
        print("MULTI: list label «Выбранным: 2»:", "Выбранным: 2" in row_txt)
        await ps.evaluate("refresh()"); await ps.wait_for_timeout(400)
        await ps.click('[data-action="open-course"]')
        await ps.click('[data-action="tab"][data-tab="hw"]'); await ps.wait_for_timeout(300)
        print("MULTI: demo student sees submit button:",
              await ps.locator(f'[data-action="submit-hw"][data-id="{hid}"]').count() == 1)

        # 2. Замена набора в просмотре: Иван → Мария
        await pt.click(f'[data-action="open-hw"][data-id="{hid}"]'); await pt.wait_for_timeout(300)
        arows = pt.locator('form[data-form="hw-assign"] .wdrow')
        checked = await pt.locator('form[data-form="hw-assign"] input:checked').count()
        print("RECIPIENTS: two prechecked:", checked == 2)
        await arows.filter(has_text="Иван Петров").locator('input').uncheck()
        await arows.filter(has_text="Мария Третья").locator('input').check()
        await pt.screenshot(path="shots/56-hw-multi.png")
        await pt.click('[data-action="hw-assign"]'); await pt.wait_for_timeout(700)
        hws = (await api(pt, "GET", "/api/state"))["j"]["db"]["homeworks"]
        hw = next(h for h in hws if h["id"] == hid)
        print("RECIPIENTS: set replaced:", hw["studentIds"] == sorted([sid2, sid3]))
        print("RECIPIENTS: visibility updated:",
              not await sees_hw(pt, tok1, hid) and await sees_hw(pt, tok3, hid))
        n3 = (await api(pt, "GET", "/api/state", token=tok3))["j"]["db"]["notifications"]
        print("RECIPIENTS: new student notified:", any((n.get("link") or {}).get("hwId") == hid for n in n3))
        await pt.click('[data-action="close-modal"]'); await pt.wait_for_timeout(200)

        # 3. Свой промт: настройки → сохранить → копируется кнопкой в форме
        await pt.click('[data-action="settings"]'); await pt.wait_for_timeout(400)
        ta = pt.locator('.tg-block textarea')
        print("PROMPT: prefilled with default:", "Ты — помощник репетитора" in await ta.input_value())
        custom = f"МОЙ ПРОМТ {TS}: верни JSON с title/kind/desc."
        await ta.fill(custom)
        await pt.click('[data-action="hw-prompt-save"]'); await pt.wait_for_timeout(600)
        me = (await api(pt, "GET", "/api/state"))["j"]["me"]
        print("PROMPT: saved to state:", me.get("hwPrompt") == custom)
        await pt.click('[data-action="close-modal"]'); await pt.wait_for_timeout(200)
        await pt.click('[data-action="new-hw"]'); await pt.wait_for_timeout(300)
        await pt.click('[data-action="hw-copy-prompt"]'); await pt.wait_for_timeout(400)
        clip = await pt.evaluate("navigator.clipboard.readText().catch(() => '')")
        print("PROMPT: copy button copies custom:", clip == custom)
        await pt.click('[data-action="close-modal"]'); await pt.wait_for_timeout(200)
        await pt.click('[data-action="settings"]'); await pt.wait_for_timeout(400)
        await pt.click('[data-action="hw-prompt-reset"]'); await pt.wait_for_timeout(600)
        me = (await api(pt, "GET", "/api/state"))["j"]["me"]
        print("PROMPT: reset to default:", me.get("hwPrompt") is None)
        print("PROMPT: textarea back to default:", "Ты — помощник репетитора" in await pt.locator('.tg-block textarea').input_value())
        await pt.click('[data-action="close-modal"]')

        print("PAGEERRORS:", errs if errs else "none")
        # уборка: ДЗ через API (каскад), ученики — прямо в БД
        await api(pt, "POST", "/api/homework-delete", {"hwId": hid})
        c = sqlite3.connect(DB)
        for uid_ in (sid2, sid3):
            c.execute("DELETE FROM notifications WHERE user_id=?", (uid_,))
            c.execute("DELETE FROM sessions WHERE user_id=?", (uid_,))
            c.execute("DELETE FROM enrollments WHERE student_id=?", (uid_,))
            c.execute("DELETE FROM users WHERE id=?", (uid_,))
        c.commit()
        left = c.execute("SELECT COUNT(*) FROM homeworks WHERE title LIKE ?", (f"%{TS}%",)).fetchone()[0]
        print("CLEANUP: hw removed:", left == 0)
        c.close(); await b.close()


asyncio.run(main())