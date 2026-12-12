import pytest
from guard import grounded as g
from guard import line_select

RECORDS = {1: (2, "Rated current: 12.5 mA (standby)"), 2: (2, "Peak current: 25 mA")}
BASE = dict(line=1, field="Rated current", condition="standby", value="12.5", unit="mA")


@pytest.mark.parametrize(
    "change,issue",
    [
        ({}, ""),
        ({"value": "2.5"}, "pair"),
        ({"condition": "active"}, "condition"),
        ({"field": "Peak current"}, "field"),
        ({"line": 3}, "line"),
        ({"line": True}, "line"),
        ({"unit": "A"}, "pair"),
        ({"value": "12.5 mA"}, "number"),
        ({"unit": "m"}, "pair"),
    ],
)
def test_anchor(change, issue):
    assert g.verify({**BASE, **change}, RECORDS) == issue


def test_citation_and_version():
    doc = dict(model="M", sha256="abc", rows=[dict(page=2, text=RECORDS[1][1])])
    ix = dict(
        model="M", sha256="abc", accepted=[dict(**BASE, page=2, source=RECORDS[1][1])]
    )
    assert g.verified_lines(doc, ix) == {1: RECORDS[1]}
    for delta in (
        dict(sha256="new"),
        dict(model="Y"),
        dict(rows=[dict(page=1, text=RECORDS[1][1])]),
    ):
        with pytest.raises(ValueError):
            g.verified_lines({**doc, **delta}, ix)
    ans = dict(valid=True, label="match", basis="12.5 mA", line=1)
    assert g.linked(ans, ix) == "match"
    for delta in (
        dict(line=2),
        dict(valid=False),
        dict(basis="12.5"),
        dict(basis="25 mA"),
    ):
        assert g.linked({**ans, **delta}, ix) == "unknown"


def test_missing_and_malformed(monkeypatch):
    doc = dict(model="A", sha256="abc", rows=[dict(page=1, text="Power 5 W")])
    monkeypatch.setattr(g, "ask", lambda *a: (None, {}))
    ix = g.build(doc)
    assert not ix["accepted"] and ix["rejected"][0]["reason"] == "invalid response"
    assert g.judge("A", "x", {})["label"] == "unknown"
    assert line_select.select(doc, "x")["label"] == "unknown"
    assert g.judge("A", "x", g.lines(doc))["label"] == "invalid"


def test_no_unit_prefix_or_negative():
    for s in ("Rated current: -12.5 mA (standby)", "Rated current: 12.5 mAh (standby)"):
        assert g.verify(BASE, {1: (1, s)}) == "pair"
