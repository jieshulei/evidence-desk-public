"""Two real tabs share a temporary workbench. Only the model answer is a fixture."""

from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from server import ROOT, Workbench, handler_for


def check(url, browser):
    context = browser.new_context()
    a, b = context.new_page(), context.new_page()
    for tab in (a, b):
        tab.set_default_timeout(8000)
        tab.goto(url)
    b.locator(".add-doc summary").click()
    b.locator("#doc-title").fill("补充数据")
    b.locator("#doc-text").fill("测试集样本数有变化。")
    a.locator("#search").click()
    expect(a.locator("#result")).to_be_visible()
    a.locator("#analyze").click()
    expect(a.locator("#analysis")).to_contain_text("模拟建议")
    a.route("**/api/analyze", lambda route: route.abort())
    a.locator("#analyze").click()
    expect(a.locator("#analysis")).to_be_empty()
    expect(a.locator("#analyze")).to_be_enabled()
    a.unroute("**/api/analyze")
    print("normal response displayed, network failure cleared old advice")
    a.locator("#note").fill("请核实样本数")

    def delay(route):
        response = route.fetch()
        assert response.status == 200
        with b.expect_response("**/api/documents") as update:
            b.locator("#add-doc").click()
        assert update.value.status == 201
        route.fulfill(response=response)

    a.route("**/api/analyze", delay)
    a.locator("#analyze").click()
    expect(a.locator("#feedback")).to_contain_text("旧候选已清除")
    expect(a.locator("#analysis")).to_be_empty()
    expect(a.locator("#candidates")).to_be_empty()
    a.locator("#search").click()
    expect(a.locator("#result")).to_be_visible()
    expect(a.locator("#note")).to_have_value("请核实样本数")
    a.locator("#claim").fill("不同的文案")
    a.locator("#search").click()
    expect(a.locator("#result")).to_be_visible()
    expect(a.locator("#note")).to_have_value("")
    print("late HTTP 200 discarded, draft restored for same claim only")
    context.close()


def run():
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        state = Workbench(Path(folder), ROOT / "data/demo_corpus.json")

        def fixture(claim, snapshot_id, top_k):
            return dict(
                available=True,
                mode="test",
                model="fixture",
                elapsed_seconds=0,
                analysis="模拟建议",
                gaps=[],
                snapshot_id=snapshot_id,
                documents_revision=state.documents_revision(),
            )

        state.model_analysis = fixture
        with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(state)) as http:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                browser = pw.chromium.launch(channel="chrome")
                check(f"http://127.0.0.1:{http.server_port}/", browser)
                browser.close()
            finally:
                http.shutdown()
                thread.join()


if __name__ == "__main__":
    run()
