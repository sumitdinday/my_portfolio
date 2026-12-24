"""Optional real-browser E2E smoke test against an isolated Uvicorn server.

Install Playwright and a Chromium binary separately. Set CHROMIUM_PATH if using a
system Chromium rather than Playwright-managed Chromium.
"""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect


def wait_for_health(url, process):
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        if process.poll() is not None:
            raise RuntimeError("Uvicorn exited before startup.")
        try:
            with urlopen(url+"/api/health",timeout=1) as response:
                if response.status==200:
                    return
        except OSError:
            time.sleep(.2)
    raise RuntimeError("Uvicorn did not start.")

def run(screenshots=False):
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        url=f"http://127.0.0.1:{port}"
        server=subprocess.Popen([sys.executable,"-m","uvicorn","campusslot.main:app","--host","127.0.0.1","--port",str(port)],
                                cwd=root,env={**os.environ,"CAMPUSSLOT_DB":directory+"/test.sqlite3"},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_for_health(url,server)
            with sync_playwright() as p:
                chromium_path=os.getenv("CHROMIUM_PATH")
                browser=p.chromium.launch(headless=True, executable_path=chromium_path, args=["--no-sandbox"])
                page=browser.new_page(viewport={"width":1440,"height":900})
                errors=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(url)
                expect(page.locator(".event-card")).to_have_count(6)
                if screenshots: page.screenshot(path=root/"docs"/"desktop.png",full_page=True)
                search=page.get_by_role("textbox",name="Search events")
                search.fill("REST")
                expect(page.locator(".event-card")).to_have_count(1)
                page.get_by_role("button",name="Join waitlist").click()
                expect(page.get_by_role("button",name="Waitlisted · #2")).to_be_visible()
                page.get_by_role("combobox",name="Demo student").select_option("2")
                page.get_by_role("button",name="My reservations").click()
                card=page.locator(".reservation").filter(has_text="Design a REST API")
                expect(card.get_by_text("Confirmed",exact=True)).to_be_visible()
                card.get_by_role("button",name="Cancel reservation").click()
                expect(card).to_have_count(0)
                page.get_by_role("combobox",name="Demo student").select_option("4")
                expect(page.locator(".reservation").filter(has_text="Design a REST API").get_by_text("Confirmed",exact=True)).to_be_visible()
                page.get_by_role("combobox",name="Demo student").select_option("1")
                expect(page.locator(".reservation").filter(has_text="Design a REST API").get_by_text("Queue position #1",exact=False)).to_be_visible()
                if screenshots: page.screenshot(path=root/"docs"/"reservations.png",full_page=True)
                page.get_by_role("combobox",name="Demo student").select_option("3")
                page.locator(".reservation").filter(has_text="Design a REST API").get_by_role("button",name="Cancel reservation").click()
                page.get_by_role("combobox",name="Demo student").select_option("1")
                expect(page.locator(".reservation").filter(has_text="Design a REST API").get_by_text("Confirmed",exact=True)).to_be_visible()
                page.get_by_role("button",name="Organizer dashboard").click()
                expect(page.get_by_role("heading",name="Event utilization")).to_be_visible()
                if screenshots: page.screenshot(path=root/"docs"/"organizer.png",full_page=True)
                page.get_by_label("Event title").fill("Browser Test Workshop")
                page.get_by_label("Capacity",exact=True).fill("1")
                page.get_by_label("Venue",exact=True).fill("Lab X")
                page.get_by_label("Description").fill("A synthetic event to verify the browser entry point.")
                page.get_by_role("button",name="Create event").click()
                expect(page.get_by_role("cell",name="Browser Test Workshop",exact=False)).to_be_visible()
                page.get_by_role("button",name="Discover events").click()
                page.get_by_role("textbox",name="Search events").fill("Browser Test Workshop")
                expect(page.locator(".event-card")).to_have_count(1)
                page.get_by_role("button",name="Reserve seat").click()
                expect(page.get_by_role("button",name="Reserved",exact=False)).to_be_visible()
                page.get_by_role("combobox",name="Demo student").select_option("2")
                page.get_by_role("button",name="Join waitlist").click()
                expect(page.get_by_role("button",name="Waitlisted · #1")).to_be_visible()
                assert not errors,errors
                mobile=browser.new_page(viewport={"width":390,"height":844}, is_mobile=True, device_scale_factor=1)
                mobile.goto(url)
                expect(mobile.locator(".event-card")).to_have_count(7)
                assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                if screenshots: mobile.screenshot(path=root/"docs"/"mobile.png",full_page=True)
                browser.close()
            print("Browser smoke passed: desktop search, queue, cancellation and FIFO promotion, organizer event creation, booking, responsive mobile.")
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()

if __name__=="__main__":
    run("--screenshots" in sys.argv)
