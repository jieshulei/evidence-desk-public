import numpy as np
import pytest
from guard import manuals as kb
from guard.manual_bench import hit


def test_scope_and_replacement(monkeypatch, tmp_path):
    def embed(items):
        return np.array([[1, 0] if "48" in s else [0, 1] for s in items])

    monkeypatch.setattr(kb, "vectors", embed)
    folder = tmp_path / "index"
    p = tmp_path / "input.md"
    p.write_text("5V\f16 bit", encoding="utf8")
    kb.build(p, "A+", folder=folder)
    p.write_text("48V", encoding="utf8")
    kb.build(p, "A", folder=folder)
    docs = kb.library(folder)
    assert kb.search(docs, "48V")[0]["model"] == "A"
    assert [r["page"] for r in kb.search(docs, "48V", "A+")] == [1, 2]
    with pytest.raises(KeyError):
        kb.search(docs, "48V", "a")
    with pytest.raises(ValueError):
        kb.build(p, "A+", folder=folder, expected="different")
    assert len(kb.library(folder)["A+"]["rows"]) == 2
    kb.build(p, "A+", folder=folder)
    assert len(kb.library(folder)["A+"]["rows"]) == 1


def test_evidence_scope():
    case = dict(model="B", page="3", anchor="48V")
    row = dict(model="B", page=3, text="48V DC")
    assert hit(case, row)
    for change in [dict(page=2), dict(model="B+"), dict(text="5V")]:
        assert not hit(case, {**row, **change})


def test_text_boundaries(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("\f\n")
    with pytest.raises(ValueError):
        kb.extract(p, "B")
    p.write_text("a" * 1300 + "\fend")
    assert [len(r["text"]) for r in kb.extract(p, "B")["rows"]] == [620, 620, 60, 3]
