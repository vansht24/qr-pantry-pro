import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend.main import app


@pytest.mark.skipif(
    os.getenv("BROWSER_TEST") != "1", reason="Requires built client and Chromium"
)
def test_browser(shop, credentials, product, monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    assert Path("dist/public/index.html").exists()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        from backend.main import origins

        origins.append(base)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CHROME_PATH"))
                for width in [1440, 390]:
                    page = browser.new_page(
                        viewport={"width": width, "height": 850}, service_workers="block"
                    )
                    page.set_default_timeout(8000)
                    page.route(
                        "**/*",
                        lambda route: (
                            route.continue_()
                            if route.request.url.startswith(base + "/")
                            else route.abort()
                        ),
                    )
                    errors = []
                    page.on("pageerror", lambda error, target=errors: target.append(str(error)))
                    page.add_init_script("""if (!localStorage.getItem('migration-checked')) {
                      localStorage.setItem('registration-store', JSON.stringify({version:0,state:{admin:{username:'draft',password:'test-only',confirmPassword:'test-only'}}}));
                      localStorage.setItem('migration-checked','yes');
                    }""")
                    page.goto(base + "/login")
                    page.locator("#username").wait_for()
                    assert page.evaluate("""() => {
                      const a = JSON.parse(localStorage.getItem('registration-store')).state.admin;
                      return a.username==='draft' && !('password' in a) && !('confirmPassword' in a)
                    }""")
                    page.locator("#username").fill(credentials["username"])
                    page.locator("#password").fill(credentials["password"])
                    page.locator("button[type=submit]").click()
                    page.wait_for_url(base + "/")
                    page.goto(base + "/inventory")
                    expect(page.get_by_text("Pear", exact=True).first).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    page.goto(base + "/quick-pos")
                    search = page.locator("input").first
                    search.fill("Pear")
                    expect(page.get_by_text("Pear", exact=True).first).to_be_visible()
                    page.goto(base + "/barcode-scanner")
                    page.get_by_placeholder("Ready to scan...").fill("A001")
                    page.get_by_placeholder("Ready to scan...").press("Enter")
                    page.get_by_text("Confirm & Add").click()
                    page.goto(base + "/checkout")
                    page.locator("#customerName").fill("Demo Customer")
                    page.locator("#paymentMethod").click()
                    page.get_by_role("option", name="Razorpay").click()
                    page.get_by_text("Complete Purchase").click()
                    page.wait_for_url("**/order-confirmation/*")
                    expect(page.get_by_text("Order Complete!")).to_be_visible()
                    assert page.request.get(base + "/api/products").json()[0][
                        "quantity_in_stock"
                    ] == (9 if width == 1440 else 8)
                    page.goto(base + "/expiry")
                    expect(page.locator("main").first).to_be_visible()
                    assert not errors, errors
                    page.close()
                from uuid import uuid4

                page = browser.new_page(service_workers="block")
                page.set_default_timeout(5000)
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(base + "/")
                        else route.abort()
                    ),
                )
                page.goto(base + "/subscribe")
                page.get_by_text("Simulate test payment").click()
                page.wait_for_url(base + "/org/register")
                page.locator('[name="orgName"]').fill("Local shop")
                page.get_by_text("Continue", exact=True).click()
                page.locator('[name="stores.0.name"]').fill("Main store")
                page.get_by_text("Continue", exact=True).click()
                page.get_by_text("Continue", exact=True).click()
                name = "shop" + uuid4().hex[:10]
                for key, value in dict(
                    username=name,
                    email=name + "@example.com",
                    full_name="Demo Owner",
                    password=credentials["password"],
                    confirmPassword=credentials["password"],
                ).items():
                    page.locator('[name="' + key + '"]').fill(value)
                assert page.evaluate(
                    """() => !('password' in JSON.parse(localStorage.getItem('registration-store')).state.admin)"""
                )
                page.locator('button[type="submit"]').click()
                page.wait_for_url(base + "/login")
                page.locator("#username").fill(name)
                page.locator("#password").fill(credentials["password"])
                page.locator("button[type=submit]").click()
                page.wait_for_url(base + "/")
                assert (
                    page.request.get(base + "/api/subscription/status").json()["status"]
                    == "active"
                )

                def queue_name():
                    u = page.request.get(base + "/api/auth/me").json()["user"]
                    name = f"PantryPalOfflineQueue:{u['orgId']}:{u['id']}"
                    page.wait_for_function(
                        "async key => (await indexedDB.databases()).some(db => db.name === key)",
                        arg=name,
                    )
                    return name

                first = queue_name()
                assert page.request.get(base + "/api/products").json() == []
                assert page.request.post(base + "/api/auth/logout").ok
                assert page.request.get(base + "/api/auth/me").status == 401
                page.goto(base + "/login")
                page.locator("#username").fill(credentials["username"])
                page.locator("#password").fill(credentials["password"])
                page.locator("button[type=submit]").click()
                page.wait_for_url(base + "/")
                assert queue_name() != first
                page.goto(base + "/billing")
                expect(page.locator("tbody tr").first).to_be_visible()
                assert not page.evaluate("document.cookie.includes('pp_rt=')")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=4)
            origins.remove(base)
