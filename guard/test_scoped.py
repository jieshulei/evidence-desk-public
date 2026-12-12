import pytest
from guard.scoped import compare, scoped, ET


@pytest.mark.parametrize(
    "claim,field,value,expected",
    [
        ("GS1200-8 设备重 497 克", "Weight (g/lb.)", "325/0.72", "conflict"),
        ("重量 1 千克", "Weight (g)", "1000", "match"),
        ("功耗 4.48 W", "Power (watt)", "4.48", "match"),
        ("6 TB 功耗 4920 mW", "6 TB", "4.92 W", "match"),
        ("4 TB 功耗 4920 mW", "6 TB", "4.92 W", "unknown"),
        ("重量 20 克", "Weight", "20", "unknown"),
        ("功耗 5 W", "Power", "5 to 6 W", "unknown"),
        ("功耗 5 W", "Power", "5 W / 6 W", "unknown"),
        ("功耗 5 W", "Power", "5 V", "unknown"),
        ("至少 5 W", "Power", "5 W", "unknown"),
        ("功耗 5 W", "Power", "±5 W", "unknown"),
        ("容量 500 MB", "Data", "500 MB/s", "unknown"),
        ("功耗 500 mW", "Power", "0.5 W", "match"),
        ("重量 300 克", "Weight (g/lb.)", "300", "unknown"),
    ],
)
def test_compare(claim, field, value, expected):
    assert (
        compare(claim, dict(anchors=[dict(text=field)], box=dict(text=value)))[0]
        == expected
    )


def test_scope():
    page = ET.Element("page", width="600", height="740")
    for y, cells in enumerate(
        [
            [(100, "Small"), (300, "Large")],
            [(5, "Model"), (100, "A1"), (200, "B2"), (300, "C3"), (400, "D4")],
            [
                (5, "Unit"),
                (50, "Mass"),
                (100, "123"),
                (200, "124"),
                (300, "125"),
                (400, "126"),
            ],
            [(50, "Width"), (100, "10"), (200, "11"), (300, "12"), (400, "13")],
            [
                (5, "Box"),
                (50, "Mass"),
                (100, "220"),
                (200, "230"),
                (300, "240"),
                (400, "250"),
            ],
        ]
    ):
        for x, text in cells:
            node = ET.SubElement(
                page, "text", left=str(x), top=str(y * 16), width="28", height="10"
            )
            ET.SubElement(node, "b").text = text
    cells = {r["box"]["text"]: r["text"] for r in scoped(page, [])}
    assert cells["12"] == "Large | C3 | Unit | Width | 12"
    assert cells["220"] == "Small | A1 | Box | Mass | 220"
