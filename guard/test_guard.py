"""Public sample and regression checks. No model downloads or network access."""

import json, io, csv, sqlite3
import pytest
from fastapi.testclient import TestClient
from guard import app as api
from guard.audit import Library, ROOT, OpenAIChat
from guard.scan import lines, pages


@pytest.fixture
def lib():
    return Library()


@pytest.mark.parametrize(
    "q,label",
    [
        ("X4 Air 全景视频支持 5.7K@60fps", "conflict"),
        ("X4 全景视频支持 5.7K@60fps", "match"),
        ("X4 Air 支持全景 8K@60fps", "conflict"),
        ("X4 Air 裸机防水 60米", "conflict"),
        ("X4 Air 搭配潜水壳防水60米", "match"),
        ("X5 裸机防水15厘米", "unknown"),
        ("X5 传感器 1/1.8 英寸", "unknown"),
        ("X5 的夜景录像模式 8K@30fps", "unknown"),
        ("X4 Air 5.7K拍摄是否可用？", "unknown"),
        ("X4 Air 手机 App 不能导出8K", "match"),
        ("X4 Air 在 iPad App 导出8K", "unknown"),
        ("X4 Air 和 X4 全景录像 5.7K@60fps", "unknown"),
        ("X4 Air 支持 8K 全景照片", "unknown"),
        ("X5 超能电池容量 2800mAh", "match"),
        ("X4 Air 传感器为 1/1.28 英寸", "conflict"),
    ],
)
def test_scope(lib, q, label):
    part = lib.check(q)[0]
    assert part["verdict"] == label
    if label == "unknown":
        assert part["evidence"] is None
    else:
        assert part["evidence"]["source_url"].startswith(
            "https://onlinemanual.insta360.com/"
        )


def test_split(lib):
    parts = lib.check("X5 全景视频最高支持 8K，且其 8K 素材在 App 内不支持导出")
    assert [p["verdict"] for p in parts] == ["match", "match"]
    assert "全景模式" in parts[0]["evidence"]["text"]
    assert "不支持导出素材" in parts[1]["evidence"]["text"]


def test_ocr():
    img = next(pages((ROOT / "studio/public/sample.png").read_bytes()))
    scanned = lines(img)
    assert any("1/1.28" in r["text"] for r in scanned)
    assert all(0 <= v <= 1 for r in scanned for v in r["box"])


def test_quote(lib, monkeypatch):
    part = lib.check("X4 Air 传感器 1/1.8英寸")[0]
    quote = part["candidates"][0]["text"]

    def answer(text):
        obj = dict(
            verdict="supports",
            analysis="核对",
            followup="",
            gaps=[],
            citations=[dict(candidate_id="1", quote=text)],
        )
        return dict(
            choices=[dict(finish_reason="stop", message=dict(content=json.dumps(obj)))]
        )

    monkeypatch.setattr(OpenAIChat, "request", lambda *a: answer(quote))
    assert lib.suggest(part)["quotes"][0]["candidate_id"] == part["candidates"][0]["id"]
    monkeypatch.setattr(OpenAIChat, "request", lambda *a: answer(quote + "改写"))
    with pytest.raises(ValueError):
        lib.suggest(part)


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB", tmp_path / "test.db")
    monkeypatch.setattr(api, "HYBRID", False)
    monkeypatch.setattr(api, "JOBS", {})
    api.JOBS["test"] = dict(state="working", name="=formula", id="test")
    api.process("test", None, "X4 Air 裸机防水 15米\nX4 Air 全景视频 5.7K@60fps")
    with TestClient(api.app) as c:
        yield c


def test_save_race_export(local):
    key = "/api/jobs/test"
    change = dict(revision=0, decision="edit", memo="=1+1")
    assert local.put(key + "/1", json=change).status_code == 200
    assert local.put(key + "/1", json=change).status_code == 409
    with sqlite3.connect(api.DB) as con:
        assert con.execute("select count(*) from reviews").fetchone()[0] == 1
    records = list(csv.reader(io.StringIO(local.get(key + "/export.csv").text)))
    assert records[2][-1] == "'=1+1" and records[1][-2] == "未复核"
    assert records[2][0] == "'=formula"
    j = local.post(
        key + "/1/recheck?revision=1", json={"text": "X4 Air 全景视频 8K@30fps"}
    ).json()
    assert j["items"][1]["decision"] == "" and j["items"][1]["verdict"] == "match"
    assert local.put(key + "/1", json=change).status_code == 409


def test_stale(local, tmp_path, monkeypatch):
    new = tmp_path / "new.json"
    new.write_bytes(api.CORPUS.read_bytes() + b"\n")
    monkeypatch.setattr(api, "CORPUS", new)
    assert (
        local.put(
            "/api/jobs/test/0", json={"revision": 0, "decision": "accept"}
        ).status_code
        == 409
    )
    assert local.get("/api/jobs/test/export.csv").status_code == 409


def test_limits(local):
    assert local.post("/api/text", json={"text": "  "}).status_code == 422
    assert (
        local.post(
            "/api/text",
            json={"text": "X5"},
            headers={"Origin": "https://external.example"},
        ).status_code
        == 403
    )
    assert local.get("/api/jobs/test/missing").status_code == 404
    api.process("test", b"not image", None)
    assert api.JOBS["test"]["state"] == "error"
