from guard.layout import Box
from guard.spatial import dense, pair_table
from guard.spatial_bench import scope
from guard.layout_report import proof


def test_merged_header_binds_only_when_tracks_repeat():
    header = [Box(0, 10, 50, 10, "Model"), Box(90, 10, 330, 10, "X100 X101 X102 X103")]
    tokens = [
        Box(x, 10, 20, 10, "X" + str(i + 100))
        for i, x in enumerate([90, 190, 290, 390])
    ]
    data = [
        [Box(0, y, 40, 10, "Weight")]
        + [Box(x, y, 20, 10, "3kg") for x in [90, 190, 290, 390]]
        for y in (30, 50)
    ]
    assert not dense([header, data[0]], tokens)
    assert dense([header, *data], tokens)[2] == tokens
    assert not dense([header, *data], tokens[:-1])


def test_page_title_and_exact_model_scope():
    rows = [[Box(180, 4, 40, 12, "X-20")]] + [
        [Box(30, y, 50, 10, "Power"), Box(350, y, 20, 10, "20 W")] for y in [30, 60, 90]
    ]
    assert [i.text for i in pair_table(rows)[1]] == ["X-20", "Power"]
    doc = dict(
        rows=[
            dict(anchors=[dict(text=k), dict(text="Power")]) for k in ("X-20", "X-200")
        ]
    )
    assert scope(doc, "X-20 用电 5 W")["rows"] == doc["rows"][:1]
    assert scope(doc, "X-200 和 X-20 是否一样") is doc


def test_evidence_requires_condition_field_and_page():
    entry = dict(text="X-20 | Power | 12 W", page=2, box=dict(text="12 W"))
    assert proof(entry, 2, "12 W", "Power", "X-20")
    for args in [
        (1, "12 W", "Power", "X-20"),
        (2, "2 W", "Power", "X-20"),
        (2, "12 W", "Power", "X-2"),
        (2, "12 W", "Output", "X-20"),
    ]:
        assert not proof(entry, *args)
