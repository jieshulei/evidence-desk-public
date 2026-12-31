"""Check direct anchors and compare equal-budget queues on a static Pages build."""

import sys
from playwright.sync_api import sync_playwright, expect


def check(browser, url, width):
    page = browser.new_page(viewport={"width": width, "height": 844})
    page.set_default_timeout(10000)
    errors, api = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: api.append(r.url) if "/api/" in r.url else None)
    page.goto(url + "#study", wait_until="domcontentloaded", timeout=60000)
    panel = page.locator(".riskPlan")
    expect(panel).to_be_visible()
    compare = panel.locator(".riskCompare strong")
    expect(compare).to_have_text(["17", "26.06", "31", "33"])
    assert (
        page.locator(".intro a")
        .get_attribute("href")
        .endswith("OD8025-IP68.pdf#page=1")
    )
    panel.get_by_role("button", name="数值矛盾", exact=True).click()
    expect(compare).to_have_text(["10", "14.33", "22", "21"])
    panel.get_by_role("button", name="全部视觉一致").click()
    expect(compare).to_have_text(["43"] * 4)
    panel.get_by_role("button", name="再加同字段多值").click()
    page.locator(".lab input[type=range]").fill("1")
    expect(compare).to_have_text(["2", "1.26", "1", "2"])
    assert page.locator("body").evaluate("el=>el.scrollWidth") <= width
    page.goto(url + "#camera")
    expect(page.locator(".region")).to_have_count(4)
    assert not errors and not api, (errors, api)
    print(width, "anchors, review queues, first batch, no API calls OK", flush=True)
    page.close()


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8918/"
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for width in (1440, 390, 360, 930):
            check(browser, url, width)
        browser.close()
