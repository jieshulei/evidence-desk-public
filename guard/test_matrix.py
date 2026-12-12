import numpy as np
from guard.matrix import columns, ruled_groups, review
from guard.layout import Box


def band(y, *texts):
    return [Box(i * 50 + 10, y, 16, 6, t, True) for i, t in enumerate(texts)]


def test_multiple_header_levels():
    rows = [
        band(10, "Code", "Net", "Open", "Peak"),
        band(18, "", "Mass", "Voltage", "Current"),
        band(26, "", "kg", "V", "A")[1:],
        band(36, "AA12345", "1", "2", "3"),
        band(46, "BB23456", "5", "6", "7"),
    ]
    assert not list(columns(rows[:-1]))
    heads = dict(columns(rows))
    assert [b.text for b in heads[110, 46]] == ["BB23456", "Open", "Voltage", "V"]


def test_span():
    pixels = np.full((90, 110), 255, dtype=np.uint8)
    pixels[[10, 50], :] = 0
    assert list(ruled_groups([band(27, "Input")], pixels, 1))[0][1:] == (10, 50)
    assert not list(ruled_groups([band(13, "Input")], pixels, 1))


def test_missing_owner():
    r = review(
        {"rows": [{"kind": "matrix", "anchors": [{"text": "R123456-20"}]}]},
        "Example",
        "R123456-2 功率为 5 W",
    )
    assert r["checked"] == "unknown" and r["call"] is None


def test_staggered_units():
    from guard.matrix import staggered

    rows = [
        band(5, "Code", "Power", "Speed", "Mass"),
        [Box(60, 12, 16, 6, "(W)")],
        [Box(110, 15, 16, 6, "(RPM)"), Box(160, 15, 16, 6, "(kg)")],
        band(28, "AB12345", "2", "300", "1"),
        band(38, "AB12346", "4", "600", "3"),
    ]
    assert [b.text for b in dict(staggered(rows))[110, 38]] == [
        "AB12346", "Speed", "(RPM)"
    ]
