from guard import reuse
import pytest


def test_numbers():
    assert reuse.decode("U")["label"] == "unknown"
    assert reuse.decode("N3.2") == dict(label="conflict", number="3.2", reason="model")
    assert reuse.decode("Y")["label"] == "invalid"
    r = dict(kind="scoped", page=1, text="power", box=dict(text="1.75 W"), anchors=[])
    assert reuse.check_amount("功率 1750 mW", r)["number"] == "1750"
    assert reuse.check_amount("功率 1.75 A", r) is None


def test_cache_boundary(tmp_path, monkeypatch):
    f = tmp_path / "doc"
    f.write_bytes(b"v1")
    monkeypatch.setattr(reuse, "visual", lambda p: ("text", []))
    monkeypatch.setattr(
        reuse, "infer", lambda s, i, t, q: ([reuse.decode("N1") for _ in q], {})
    )
    a = reuse.Batch(f, "demo", "direct")
    assert a.review(["v"])["exact"] == 0
    assert a.review(["v"])["exact"] == 1
    assert a.review(["w"])["exact"] == 0
    f.write_bytes(b"v2")
    with pytest.raises(ValueError):
        a.review(["v"])


def test_changed_value_reuses_field_not_verdict(tmp_path, monkeypatch):
    f = tmp_path / "doc"
    f.write_bytes(b"v1")
    monkeypatch.setattr(reuse.matrix, "parse", lambda p, **kw: {})
    calls = []

    def select(doc, title, q, **kw):
        calls.append(q)
        return dict(
            row=dict(
                kind="scoped",
                page=1,
                text="Rated 4.2 A",
                box=dict(text="4.2 A"),
                anchors=[],
            ),
            call={"tokens": 5},
        )

    monkeypatch.setattr(reuse.matrix, "review", select)
    a = reuse.Batch(f, "example", "desk")
    first = a.review(["电流 4.2 A"])
    second = a.review(["电流 5 A", "电流 4.2 A"])
    assert len(calls) == 1
    assert first["answers"][0]["label"] == "match"
    assert second["answers"][0]["label"] == "conflict"
    assert (second["exact"], second["field_reuse"]) == (1, 1)


def test_unresolved_visual_fallback(tmp_path, monkeypatch):
    f = tmp_path / "doc"
    f.write_bytes(b"v1")
    monkeypatch.setattr(reuse.matrix, "parse", lambda p, **kw: {})
    monkeypatch.setattr(
        reuse.matrix, "review", lambda *a, **kw: dict(row=None, call=None)
    )
    monkeypatch.setattr(reuse, "visual", lambda p: ("text", ["page"]))

    def infer(source, images, title, queries):
        assert images == ["page"]
        return [reuse.decode("U") for q in queries], {}

    monkeypatch.setattr(reuse, "infer", infer)
    a = reuse.Batch(f, "example", "desk")
    assert a.review(["长度 10 cm"])["answers"][0]["route"] == "visual"


def test_no_cache_for_invalid(tmp_path, monkeypatch):
    f = tmp_path / "doc"
    f.write_bytes(b"v1")
    monkeypatch.setattr(reuse, "visual", lambda p: ("text", ["page"]))
    monkeypatch.setattr(reuse, "ask", lambda *a: ([], dict(stop="stop")))
    a = reuse.Batch(f, "example", "direct")
    assert a.review(["长度 10 cm"])["answers"][0]["label"] == "invalid"
    assert a.review(["长度 10 cm"])["exact"] == 0
