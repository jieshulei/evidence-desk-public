"""Chrome regression. Pass the Python executable with requirements-guard installed."""

import csv
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect
from contextlib import contextmanager
import os
import subprocess
import time
import urllib.request


@contextmanager
def service(command, url):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("EVIDENCE_", "SPECGUARD_"))
    }
    child = subprocess.Popen(command, env=env)
    try:
        for _ in range(200):
            if child.poll() is not None:
                raise RuntimeError("startup failed")
            try:
                with urllib.request.urlopen(url, timeout=1) as res:
                    assert res.status == 200
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError(url)
        yield
    finally:
        child.terminate()
        child.wait(10)


def run(py):
    url = "http://127.0.0.1:18937/"
    with TemporaryDirectory() as d:
        server = (
            "import uvicorn,sys; from pathlib import Path; from guard import app as api; "
            "api.DB=Path(sys.argv[1])/'temp.db'; api.HYBRID=False; "
            "uvicorn.run(api.app,host='127.0.0.1',port=18937,log_level='warning')"
        )
        with service([py, "-c", server, d], url), sync_playwright() as p:
            b = p.chromium.launch(channel="chrome")
            a = b.new_page(viewport=dict(width=1366, height=850))
            a.set_default_timeout(8000)
            errors = []
            a.on("pageerror", lambda e: errors.append(str(e)))
            a.goto(url)
            click = lambda s: a.get_by_role("button", name=s, exact=True).click()
            click("粘贴文案")
            original = "X4 Air 裸机防水 60米"
            a.get_by_role("dialog").locator("textarea").fill(original)
            click("开始核查")
            expect(a.locator(".entry.open .line")).to_contain_text(original)
            click("需修改")
            a.get_by_label("复核备注").fill("有壳才行")
            click("导出报告")
            expect(a.get_by_role("alert")).to_contain_text("未保存")
            print("blocked dirty export", flush=True)
            click("关闭")

            def lose_reply(route):
                response = route.fetch()
                assert response.status == 200
                route.abort()

            a.route("**/api/jobs/*/0?version=0", lose_reply)
            click("保存")
            expect(a.get_by_role("alert")).to_contain_text("连接中断")
            a.unroute("**/api/jobs/*/0?version=0")
            a.once("dialog", lambda dialog: dialog.accept())
            click("重新载入任务")
            expect(a.locator(".notice")).to_contain_text("已载入服务器记录")
            expect(a.get_by_label("复核备注")).to_have_value("有壳才行")

            def report():
                with a.expect_download() as event:
                    click("导出报告")
                return list(
                    csv.DictReader(
                        io.StringIO(event.value.path().read_text("utf-8-sig"))
                    )
                )

            rows = report()
            assert (
                len(rows) == 1
                and rows[0]["备注"] == "有壳才行"
                and rows[0]["人工复核"] == "需修改"
            )
            print("committed save + lost response -> reload -> CSV matches", flush=True)
            click("纠正")
            fixed = "X4 Air 搭配潜水壳防水60米"
            a.get_by_role("dialog").locator("textarea").fill(fixed)
            click("开始核查")
            expect(a.locator(".entry.open .tag")).to_have_text("一致")
            row = report()[0]
            assert (row["原始识别"], row["待核文案"], row["人工复核"], row["备注"]) == (
                original,
                fixed,
                "未复核",
                "",
            )
            print("correction preserved original and cleared old decision", flush=True)

            def delayed(route):
                # The model answer is a fixture. The intervening save and live read are real.
                r = a.request.put(
                    route.request.url.split("/suggest")[0],
                    data=dict(revision=2, decision="pending"),
                )
                assert r.status == 200
                route.fulfill(
                    json=[dict(verdict="supports", analysis="迟到的旧建议", quotes=[])]
                )

            a.route("**/suggest?revision=*", delayed)
            a.locator(".ai").click()
            expect(a.get_by_role("alert")).to_contain_text("文案已变化")
            expect(a.locator("body")).not_to_contain_text("迟到的旧建议")
            click("导出报告")
            expect(a.get_by_role("alert")).to_contain_text("列表已变化")
            click("重新载入任务")
            expect(a.locator(".notice")).to_be_visible()
            assert report()[0]["人工复核"] == "待补证"
            print(
                "delayed hint discarded + stale export rejected + pending restored",
                flush=True,
            )
            a.locator("input[type=file]").set_input_files("studio/public/sample.png")
            expect(a.locator(".entry")).to_have_count(4, timeout=45000)
            assert a.locator(".entry .tag").all_text_contents() == [
                "冲突",
                "冲突",
                "一致",
                "冲突",
            ]
            print(
                "real sample upload OCR, verdicts",
                a.locator(".tag").all_text_contents(),
            )
            assert not errors, errors
            b.close()


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else sys.executable)
