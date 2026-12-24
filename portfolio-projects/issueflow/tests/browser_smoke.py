"""Optional real-browser smoke test: pip install playwright; playwright install chromium."""
from pathlib import Path
import os
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    with tempfile.TemporaryDirectory() as temp:
        port=free_port()
        url=f"http://127.0.0.1:{port}"
        env={**os.environ,"ISSUEFLOW_DB":str(Path(temp)/"demo.sqlite"),"ISSUEFLOW_DEMO":"1"}
        server=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port",str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:
                    with urlopen(url+"/api/health",timeout=1) as response:
                        if response.status == 200: break
                except OSError: time.sleep(.1)
            else: raise RuntimeError("Server startup failed")
            with sync_playwright() as p:
                options = {"headless":True}
                if os.environ.get("CHROMIUM_PATH"): options["executable_path"]=os.environ["CHROMIUM_PATH"]
                browser=p.chromium.launch(**options)
                page=browser.new_page(viewport={"width":1440,"height":1000})
                errors=[]
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url)
                expect(page.get_by_text("8 issues",exact=True)).to_be_visible()
                if os.environ.get("SCREENSHOT_DIR"):
                    dest=Path(os.environ["SCREENSHOT_DIR"]); dest.mkdir(exist_ok=True,parents=True)
                    page.screenshot(path=str(dest/"dashboard.png"),full_page=True)
                page.get_by_role("button",name="New issue").click()
                page.get_by_label("Title",exact=True).fill("Browser test issue")
                page.get_by_label("Description",exact=True).fill("A real UI interaction")
                page.get_by_label("Assignee",exact=True).fill("QA Tester")
                page.get_by_label("Component",exact=True).fill("API")
                page.get_by_label("Priority",exact=True).select_option("Critical")
                page.get_by_role("button",name="Create issue").click()
                expect(page.get_by_text("9 issues",exact=True)).to_be_visible()
                page.get_by_role("searchbox").fill("Browser test issue")
                expect(page.get_by_text("1 issue",exact=True)).to_be_visible()
                page.get_by_role("button",name="ISS-009 Browser test issue").click()
                expect(page.get_by_role("heading",name="Change history")).to_be_visible()
                page.get_by_label("Status",exact=True).select_option("Resolved")
                page.get_by_role("button",name="Save changes").click()
                expect(page.locator("tbody")).to_contain_text("Resolved")
                page.get_by_label("Filter by status").select_option("Open")
                expect(page.get_by_text("No matching issues. Try changing your filters.")).to_be_visible()
                page.get_by_role("button",name="Clear filters").click()
                expect(page.get_by_text("9 issues",exact=True)).to_be_visible()
                page.get_by_role("button",name="ISS-009 Browser test issue").click()
                expect(page.locator("#history")).to_contain_text("status: Open → Resolved")
                page.get_by_role("button",name="Cancel").click()
                page.get_by_role("button",name="All issues").click()
                expect(page.get_by_role("heading",name="All issues")).to_be_visible()
                expect(page.locator("#overview")).to_be_hidden()
                page.set_viewport_size({"width":390,"height":844})
                page.get_by_role("button",name="Overview").click()
                expect(page.get_by_role("heading",name="Issue overview")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth"), "Unexpected page overflow on mobile"
                if os.environ.get("SCREENSHOT_DIR"): page.screenshot(path=str(dest/"mobile.png"),full_page=True)
                assert not errors, errors
                browser.close()
            print("Browser smoke passed: seed dashboard, create, filter, edit, audit history, clear filters, nav, mobile layout.")
        finally:
            server.terminate();server.wait(timeout=10)


if __name__=="__main__":
    main()
