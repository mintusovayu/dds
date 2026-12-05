from pathlib import Path

from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parent
jobs={
 "desktop-search": ("mockups/search.html",1440,1000),
 "desktop-document": ("mockups/document.html",1440,1000),
 "login": ("mockups/login.html",1440,900),
 "mobile-search": ("mockups/mobile.html",390,844),
 "design-system": ("mockups/system.html",1440,1000),
 "tag-card": ("mockups/tag.html",1440,1000),
 "supervisor": ("mockups/supervisor.html",1440,1000),
}
with sync_playwright() as p:
    b=p.chromium.launch(headless=True)
    for name,(rel,w,h) in jobs.items():
        page=b.new_page(viewport={"width":w,"height":h}, device_scale_factor=2)
        page.goto((root/rel).as_uri())
        page.wait_for_timeout(300)
        page.screenshot(path=str(root/"renders"/f"{name}.png"), full_page=False)
        print(name, w, h)
        page.close()
    b.close()
