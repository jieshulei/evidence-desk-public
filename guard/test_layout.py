from xml.etree.ElementTree import Element, SubElement
from guard.layout import anchored


def page(*items):
    p = Element("page", width="600")
    for y, x, s in items:
        SubElement(p, "text", top=str(y), left=str(x), height="10", width="48").text = s
    return list(anchored(p))


def test_grid_and_order():
    a = page(
        (10, 20, "Field"),
        (10, 150, "Indoor"),
        (10, 300, "Outdoor"),
        (25, 20, "Time"),
        (25, 150, "5 h"),
        (25, 300, "3 h"),
        (40, 20, "Power"),
        (40, 150, "3 W"),
        (40, 300, "4 W"),
    )
    assert [r["text"] for r in a] == [
        "Indoor | Time | 5 h",
        "Outdoor | Time | 3 h",
        "Indoor | Power | 3 W",
        "Outdoor | Power | 4 W",
    ]
    assert [a["y"] for a in a[-1]["anchors"]] == [10, 40]


def test_column_scope_and_reset():
    a = page(
        (10, 10, "Indoor:"),
        (10, 200, "Outdoor:"),
        (25, 10, "Time 8 h"),
        (25, 200, "Time 4 h"),
        (40, 10, "Off:"),
        (55, 10, "Time 11 h"),
        (400, 10, "Time 7 h"),
    )
    assert [r["text"] for r in a] == [
        "Indoor: | Time 8 h",
        "Outdoor: | Time 4 h",
        "Off: | Time 11 h",
        "Time 7 h",
    ]
    assert page((5, 10, "Time 3 h"))[0]["anchors"] == []


def test_numeric_suffix_does_not_replace_section():
    a = page((10, 10, "Modes:"), (20, 10, "Speed at 20 C:"), (30, 10, "Runtime 3 h"))
    assert a[-1]["text"] == "Modes: | Runtime 3 h"


def test_sparse_groups_not_a_grid():
    a = page(
        (10, 10, "Indoor"),
        (10, 200, "Outdoor"),
        (20, 10, "Power"),
        (20, 200, "3 W"),
        (20, 300, "4 W"),
    )
    assert all(r["kind"] != "table" for r in a)


def test_blind_comparison():
    from guard.ownership import decide, masked

    def check(q, text):
        return decide(q, dict(box=dict(text=text)))[0]

    assert masked("版本 2 机身 0.17 千克") == "版本 2 机身 □ 千克"
    assert check("重量 131 克", "0.143lb/0.065kg") == "conflict"
    assert check("重量 65 克", "0.143lb/0.065kg") == "match"
    assert check("重量 65 克", "0.065kg 0.131kg") == "unknown"
    assert check("长度 0.2 米", "20cm USB 3.0 cable") == "match"
    assert check("功率 1 瓦", "1000 mW") == "match"
    assert check("最大温度 70 ℃", "0 to 40º C") == "unknown"
    assert check("速度 20 Mbps", "20 MB/s") == "unknown"
    assert check("重量 65 克", "65 g/kg") == "unknown"
    assert check("重量 65 克", "-65 g") == "unknown"
    assert check("至少 3 米", "4 m") == "unknown"
