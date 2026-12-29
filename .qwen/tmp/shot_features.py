import pathlib
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8010/"
TMP = pathlib.Path(".qwen/tmp")
(TMP / "konspekt.txt").write_text("Конспект: производная и предел.\n", encoding="utf-8")


def login(pg, role):
    pg.goto(URL)
    pg.wait_for_timeout(600)
    pg.click('[data-action="go-auth"][data-tab="login"]')
    pg.wait_for_timeout(300)
    pg.click(f'[data-action="demo"][data-role="{role}"]')
    pg.wait_for_timeout(800)


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg, "tutor")
    pg.click('[data-action="open-course"]')
    pg.wait_for_timeout(500)
    pg.screenshot(path=str(TMP / "ft_header.png"), clip={"x": 0, "y": 60, "width": 1440, "height": 220})
    # rename
    pg.click('[data-action="edit-course"]')
    pg.wait_for_timeout(300)
    pg.fill('.modal input[name="title"]', "Математика PRO")
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(500)
    print("rename:", pg.eval_on_selector("#app h1", "e => e.textContent"))
    # lesson with checkboxes + file
    pg.click('.pagehead [data-action="new-lesson"], [data-action="new-lesson"]')
    pg.wait_for_timeout(300)
    boxes = pg.locator('.modal input[type="checkbox"]:not(#l-repeat):not(.wd-check)')
    print("student checkboxes:", boxes.count())
    for i in range(boxes.count()):
        boxes.nth(i).check()
    pg.fill("#l-topic", "Производная и предел")
    pg.set_input_files("#l-files", str(TMP / "konspekt.txt"))
    pg.screenshot(path=str(TMP / "ft_lesson_modal.png"), clip={"x": 300, "y": 0, "width": 840, "height": 900})
    pg.click('.modal button[type="submit"]')
    pg.wait_for_timeout(600)
    pg.click('[data-action="tab"][data-tab="schedule"]')
    pg.wait_for_timeout(400)
    clip_n = pg.locator('[data-action="lesson-files"]').count()
    print("row clips:", clip_n)
    if clip_n:
        pg.click('[data-action="lesson-files"]')
        pg.wait_for_timeout(300)
        print("files modal:", pg.eval_on_selector(".modal", "e => e.textContent.includes('konspekt.txt')"))
        pg.screenshot(path=str(TMP / "ft_files_modal.png"), clip={"x": 300, "y": 100, "width": 840, "height": 600})
        pg.click('.modal [data-action="close-modal"]')
        pg.wait_for_timeout(200)
    # delete course
    pg.click('.pagehead [data-action="delete-course"], header [data-action="delete-course"], [data-action="delete-course"]')
    pg.wait_for_timeout(300)
    print("delete modal text ok:", pg.eval_on_selector(".modal", "e => e.textContent.includes('останутся в базе')"))
    pg.screenshot(path=str(TMP / "ft_delete_modal.png"), clip={"x": 300, "y": 100, "width": 840, "height": 600})
    pg.get_by_role("button", name="Удалить", exact=True).click()
    pg.wait_for_timeout(700)
    print("after delete: PRO cards =", pg.locator("h3", has_text="PRO").count(), "url view dash:", pg.eval_on_selector(".main", "e => e.textContent.slice(0, 20)"))
    pg.close()
    # student sees no archived course
    pg = b.new_page(viewport={"width": 390, "height": 844})
    login(pg, "student")
    print("student PRO cards:", pg.locator("h3", has_text="PRO").count())
    pg.close()
    b.close()
    print("pageerrors:", errs if errs else "none")
print("FEATURE SHOTS OK")
