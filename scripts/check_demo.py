"""Exercise only an isolated local mock demo. All writes use newly created fixtures."""

import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

values = dict(
    line.split("=", 1)
    for line in Path(".env").read_text().splitlines()
    if line.startswith("DEMO_")
)
base = "http://127.0.0.1:" + str(int(values["DEMO_PORT"]))
tag = uuid4().hex[:7]
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_PATH"))
    page = browser.new_page(viewport={"width": 1440, "height": 900}, service_workers="block")
    page.set_default_timeout(6500)
    page.route(
        "**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort()
    )
    api = page.request
    assert api.get(base + "/health/ready").json()["status"] == "ok"
    assert api.get(base + "/api/plans").json()["mock"] is True
    page.goto(base + "/login")
    page.locator("#username").fill("demo")
    page.locator("#password").fill(values["DEMO_PASSWORD"])
    page.locator("button[type=submit]").click()
    page.wait_for_url(base + "/")
    expect(page.locator("main")).to_be_visible()

    def products():
        return api.get(base + "/api/products").json()

    assert len(products()) >= 12
    assert len(api.get(base + "/api/customers").json()) >= 3
    print("Login, health, dashboard and seed passed", flush=True)
    page.goto(base + "/expiry")
    expect(page.get_by_text("Fresh Milk", exact=True).first).to_be_visible()
    page.goto(base + "/customers")
    expect(page.get_by_text("Asha Rao", exact=True).first).to_be_visible()
    page.get_by_role("button", name="Add Customer").first.click()
    page.locator("#name").fill("Test " + tag)
    page.locator("#phone").fill("000" + str(int(tag, 16)).zfill(9)[-7:])
    page.locator("form button[type=submit]").click()
    expect(page.get_by_text("Test " + tag, exact=True).first).to_be_visible()
    print("Expiry and customer creation passed", flush=True)
    page.goto(base + "/inventory/add")
    name = "Demo Tea " + tag
    page.locator("#name").fill(name)
    page.locator("form [role=combobox]").first.click()
    page.get_by_role("option", name="Beverages").click()
    for field, value in dict(mrp=90, buying_cost=65, quantity_in_stock=8).items():
        page.locator("#" + field).fill(str(value))
    page.locator("form button[type=submit]").click()
    page.wait_for_url(base + "/inventory")
    product = next(p for p in products() if p["name"] == name)
    pid = product["id"]
    path = base + "/api/products/" + pid
    page.goto(base + "/inventory/edit/" + pid)
    expect(page.locator("#name")).to_have_value(name)
    page.locator("#name").fill(name + " edited")
    expect(page.locator("#quantity_in_stock")).to_be_disabled()
    page.get_by_text("Save changes", exact=True).click()
    page.wait_for_url(base + "/inventory")
    assert api.get(path).json()["quantity_in_stock"] == 8
    assert (
        api.patch(
            path + "/stock", data=dict(operation="set", expected_quantity=8, quantity=11)
        ).json()["quantity_in_stock"]
        == 11
    )
    assert api.post(path + "/generate-qr").json()["qr_code_image"].startswith("data:image/png")
    code = api.post(path + "/generate-barcode").json()["barcode"]
    assert api.get(base + "/api/products/search/" + code).json()["name"] == name + " edited"
    assert (
        api.patch(path + "/stock", data=dict(operation="add", quantity=3)).json()[
            "quantity_in_stock"
        ]
        == 14
    )
    assert api.delete(path).ok
    assert api.get(path).status == 404
    print("Product CRUD, stock adjustment, QR and barcode passed", flush=True)
    page.goto(base + "/barcode-scanner")
    before = next(p for p in products() if p["barcode"] == "PP0001")["quantity_in_stock"]
    page.get_by_placeholder("Ready to scan...").fill("PP0001")
    page.get_by_placeholder("Ready to scan...").press("Enter")
    page.get_by_text("Confirm & Add").click()
    page.goto(base + "/checkout")
    page.locator("#customer").click()
    page.get_by_role("option", name="Asha Rao").first.click()
    page.locator("#paymentMethod").click()
    page.get_by_role("option", name="Razorpay").click()
    page.get_by_text("Complete Purchase").click()
    page.wait_for_url("**/order-confirmation/*")
    expect(page.get_by_text("Order Complete!")).to_be_visible()
    bill = page.url.split("/")[-1]
    receipt = api.get(base + "/api/bills/" + bill).json()
    assert receipt["finalized_at"] and receipt["items"][0]["quantity"] == 1
    assert (
        next(p for p in products() if p["barcode"] == "PP0001")["quantity_in_stock"]
        == before - 1
    )
    print("Mock purchase, receipt and single deduction passed", flush=True)
    for width in [1440, 390]:
        page.set_viewport_size(dict(width=width, height=900))
        page.goto(base + "/billing")
        expect(page.locator("tbody tr").first).to_be_visible()
        for route in ["/", "/inventory", "/quick-pos", "/expiry"]:
            page.goto(base + route)
            expect(
                page.locator("input").first if route == "/quick-pos" else page.locator("main")
            ).to_be_visible()
            page.wait_for_timeout(1550)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                route,
                width,
            )
            if os.getenv("DEMO_SHOTS") and route in ("/", "/inventory"):
                page.screenshot(
                    path=Path(os.environ["DEMO_SHOTS"])
                    / f"{route[1:] or 'dashboard'}-{width}.png"
                )
    assert api.post(base + "/api/auth/logout").ok
    assert api.get(base + "/api/auth/me").status == 401
    print("Sales history, mobile/desktop layout and logout passed")
    browser.close()
