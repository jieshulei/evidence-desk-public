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
