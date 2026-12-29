"""UI-проверка блока «Telegram-уведомления» в окне «Уведомления».

Запуск: живой server.py (URL) + общий KAFEDRA_DB; имя бота и привязки
сеются прямо в БД (tg_meta/tg_links) — сеть Telegram не используется.
Проверки: блок виден ученику и репетитору (у репетитора ещё блок промта),
код/ссылка на бота, список чатов с режимами, «Обновить код» (новый код),
«Отключить» (чат уходит).
"""
import asyncio, os, sqlite3
from playwright.async_api import async_playwright

URL = os.environ.get("KAFEDRA_URL_TEST") or "http://127.0.0.1:8000/"
DB = os.environ.get("KAFEDRA_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kafedra.db")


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


async def open_settings(page):
    await page.click('[data-action="settings"]'); await page.wait_for_timeout(400)


async def open_notifs(page):
    await page.click('[data-action="notif-settings"]:visible'); await page.wait_for_timeout(400)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        errs = []
        ps = await (await b.new_context(viewport={"width": 1440, "height": 900})).new_page()
        pt = await (await b.new_context(viewport={"width": 1440, "height": 900})).new_page()
        for pg in (ps, pt):
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await login(ps, "student"); await login(pt, "tutor")
        sid = (await api(ps, "GET", "/api/state"))["j"]["me"]["id"]
        c = sqlite3.connect(DB)
        c.execute("INSERT OR REPLACE INTO tg_meta VALUES('username','kafedra_test_bot')")
        c.execute("INSERT INTO tg_links(id,chat_id,student_id,mode,name,created_at) VALUES('tgshot1',900001,?,'parent','Мама Ивана',1)", (sid,))
        c.execute("INSERT INTO tg_links(id,chat_id,student_id,mode,name,created_at) VALUES('tgshot2',900002,?,'student','Иван Петров',2)", (sid,))
        c.commit()
        await ps.evaluate("refresh()"); await pt.evaluate("refresh()"); await ps.wait_for_timeout(500)

        # 1. Блок виден ученику, код и ссылка на бота
        await open_notifs(ps)
        print("BLOCK: visible for student:", await ps.locator(".tg-block").count() == 1)
        code = (await api(ps, "GET", "/api/state"))["j"]["me"]["tgCode"]
        pill = await ps.locator(".tg-block .codepill").inner_text()
        print("CODE: pill shows tgCode:", code in pill)
        href = await ps.locator('[data-action="open-tg-bot"]').get_attribute("href")
        print("LINK: deep link correct:", href == f"https://t.me/kafedra_test_bot?start={code}")

        # 2. Список чатов с режимами
        rows = ps.locator(".tg-block .row")
        print("LINKS: two chats listed:", await rows.count() == 2)
        txt = await ps.locator(".tg-block").inner_text()
        print("LINKS: names and modes:", all(s in txt for s in ("Мама Ивана", "Родитель", "Иван Петров", "Ученик")))

        # 3. Обновить код: старый меняется, привязки остаются
        await ps.click('[data-action="tg-regen"]'); await ps.wait_for_timeout(800)
        code2 = (await api(ps, "GET", "/api/state"))["j"]["me"]["tgCode"]
        pill2 = await ps.locator(".tg-block .codepill").inner_text()
        print("REGEN: new code shown, links intact:", code2 != code and code2 in pill2 and await rows.count() == 2)

        # 4. Отключить чат: строка уходит из UI и БД
        await ps.click('[data-action="tg-unlink"][data-id="tgshot1"]'); await ps.wait_for_timeout(800)
        n = c.execute("SELECT COUNT(*) FROM tg_links WHERE id='tgshot1'").fetchone()[0]
        print("UNLINK: row gone from UI and DB:", await rows.count() == 1 and n == 0)
        await ps.screenshot(path="shots/48-tg-profile.png")

        # 5. У репетитора: TG-блок в «Уведомлениях», блок промта — в настройках
        await open_notifs(pt)
        print("TUTOR: tg block:", await pt.locator(".tg-block").count() == 1)
        tcode = (await api(pt, "GET", "/api/state"))["j"]["me"]["tgCode"]
        tpill = await pt.locator(".tg-block .codepill").inner_text()
        print("TUTOR: pill shows tgCode:", tcode in tpill)
        thref = await pt.locator('[data-action="open-tg-bot"]').get_attribute("href")
        print("TUTOR: deep link correct:", thref == f"https://t.me/kafedra_test_bot?start={tcode}")
        await pt.keyboard.press("Escape"); await pt.reload(); await pt.wait_for_timeout(1200)
        await open_settings(pt)
        print("TUTOR: prompt textarea prefilled:", "Ты — помощник репетитора" in await pt.locator('.tg-block textarea').input_value())

        print("PAGEERRORS:", errs if errs else "none")
        # уборка: тестовые привязки и имя бота
        c.execute("DELETE FROM tg_links WHERE id IN ('tgshot1','tgshot2')")
        c.execute("DELETE FROM tg_meta WHERE key='username' AND value='kafedra_test_bot'")
        c.commit(); c.close()
        await b.close()


asyncio.run(main())
