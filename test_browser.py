from pathlib import Path
from playwright.sync_api import sync_playwright
import os
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv("BROWSER_BIN") or None, args=["--no-sandbox","--disable-gpu"])
    for width in (375,768,1440):
        page=browser.new_page(viewport={"width":width,"height":920},offline=True)
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.goto(Path("index.html").resolve().as_uri())
        assert not errors,errors
        assert page.locator("article").count()==25 and page.locator(".kpi").count()==21
        assert page.evaluate("document.documentElement.scrollWidth")<=width
        page.screenshot(path=f"/tmp/{width}.png")
        for idx in [page.locator('#week option').count()-1,0]:
            page.select_option('#week',index=idx)
            assert page.locator('article').count()==25
            assert page.locator('article a.original[href^="https://"]').count()==25
        for idx in [-1,0]:
            page.select_option("#kw",index=(page.locator("#kw option").count()-1 if idx<0 else 0))
            assert page.locator(".kpi").count()==21
            assert page.locator("#kdate").inner_text().endswith("News dated separately")
        for btn in ["#ksave","#download"]:
            with page.expect_download() as save: page.locator(btn).click()
            assert save.value.suggested_filename.endswith(".json")
        page.locator('a[href="#electrification"]').click()
        assert page.locator('#electrification').evaluate("e=>e.open")
        page.locator("#toggle-all").click()
        assert page.locator(".section[open]").count()==7
        assert not errors,errors
        print("Offline reader OK",width)
        page.close()
    browser.close()
