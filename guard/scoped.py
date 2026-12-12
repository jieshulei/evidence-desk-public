"""Scope geometry and typed equality for text PDFs. No catalogue or scoring keys."""

from pathlib import Path
from decimal import Decimal
from statistics import median
import hashlib, re, subprocess
from xml.etree import ElementTree as ET
from guard import layout, spatial, ownership

UNITS = {
    **ownership.UNITS,
    "watt": ("W", 1),
    "watts": ("W", 1),
    "lb": ("g", Decimal("453.59237")),
    "in": ("mm", Decimal("25.4")),
    "inch": ("mm", Decimal("25.4")),
    "英寸": ("mm", Decimal("25.4")),
    "GB": ("MB", 1000),
    "MB": ("MB", 1),
    "TB": ("MB", 1000000),
    "Wh": ("Wh", 1),
    "kWh": ("Wh", 1000),
    "L": ("ml", 1000),
    "mL": ("ml", 1),
    "升": ("ml", 1000),
    "毫升": ("ml", 1),
    "ppm": ("ppm", 1),
    "页/分钟": ("ppm", 1),
    "rpm": ("rpm", 1),
    "转/分钟": ("rpm", 1),
    "nit": ("nit", 1),
    "cd/m²": ("nit", 1),
    "尼特": ("nit", 1),
}
NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
UNIT = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
MEASURE = re.compile(
    r"(?<![\d.,A-Za-z])(" + NUM + r")\s*(" + UNIT + r")(?![A-Za-z0-9²³/])"
)
AMBIG = re.compile(
    r"[±≤≥<>~≈−]|(?:^|\s)-\s*\d|\d\s*(?:[-–—至～]|to\b|[x×])\s*\d|至少|超过|不少于|高于|低于|以上|以下|约|大于|小于|不满|不高于|不低于",
    re.I,
)


def norm(n, u):
    dim, scale = UNITS[u]
    return dim, Decimal(n.replace(",", "")) * scale


def compare(claim, row):
    """Require an unambiguous scalar. Never infer units from the proposed value."""

    def wait(reason):
        return "unknown", reason

    if not row:
        return wait("没有证据")
    q = list(MEASURE.finditer(claim))
    if (
        not q
        or AMBIG.search(re.sub(r"\b[A-Za-z][\w.-]*-\d[\w.-]*", "", claim))
        or claim[: q[-1].start()].rstrip().endswith("-")
    ):
        return wait("待核值缺失或涉及范围")
    # An earlier quantity is allowed only when it names an inherited variant.
    headers = " ".join(b["text"] for b in row["anchors"])
    for m in q[:-1]:
        if not re.search(
            r"(?<!\d)" + re.escape(m[1]) + r"\s*" + re.escape(m[2]) + r"\b", headers
        ):
            return wait("多值或版本不符")
    target, value = norm(*q[-1].groups())
    src = row["box"]["text"].strip().rstrip(".")
    if AMBIG.search(src) or re.search(r"\d\s*[x×]\s*\d", src):
        return wait("范围或多维参数")
    units = []
    vals = [norm(*m.groups()) for m in MEASURE.finditer(src)]
    if not vals and re.fullmatch(NUM + r"(?:\s*/\s*" + NUM + r")*", src):
        nums = re.split(r"\s*/\s*", src)
        for b in reversed(row["anchors"][-1:]):
            units = re.findall(r"(?<![\w])(" + UNIT + r")(?![\w²³])", b["text"])
            if units:
                if (
                    len(units) != len(nums)
                    or re.search(r"/\s*[a-zA-Z]+", b["text"])
                    and len(nums) == 1
                ):
                    return wait("单位列无法一一对应")
                vals = [norm(n, u) for n, u in zip(nums, units, strict=True)]
                break
    if len(vals) > 1 and not units:
        return wait("多项测量")
    selected = [v for d, v in vals if d == target]
    if not selected or (len(selected) > 1 and len(set(selected)) != 1):
        # Paired columns (g/lb, mm/in) often round the converted value.
        if (
            not vals
            or len(q) != 1
            or not re.fullmatch(NUM + r"\s*/\s*" + NUM, src)
            or len(vals) != 2
        ):
            return wait("无唯一同量纲参数")
        if target != vals[0][0] or target != vals[1][0] or len(set(units)) != 2:
            return wait("双单位不明确")
        try:
            actual = vals[[UNITS[u] for u in units].index(UNITS[q[-1][2]])][1]
        except ValueError:
            return wait("双单位换算需复核")
    else:
        actual = selected[0]
    return (
        "match" if actual == value else "conflict"
    ), f"待核 {value:f} {target}，原文 {actual:f} {target}"


def scoped(page, words):
    bands = [r for r in layout.rows(page) if r]
    if not bands:
        return
    typical = median(b.h for r in bands for b in r)
    title = []
    section = []
    headers = []
    groups = []
    overrides = {}
    for i, band in enumerate(bands):
        left = band[0]
        if (
            i
            and left.y - bands[i - 1][0].y > max(65, 6 * typical)
            and not (
                headers
                and layout.is_heading(left)
                and any(
                    len(r) > 1
                    and any(
                        h[-1].alignment(b) <= typical for h in headers for b in r[1:]
                    )
                    for r in bands[i + 1 : i + 3]
                )
            )
        ):
            headers = []
            groups = []
            section = []
        if (
            not headers
            and len(band) == 1
            and left.y < int(page.get("height")) * 0.3
            and left.h >= typical * 1.45
        ):
            title = [t for t in title if t.h > left.h or t.y + t.h >= left.y - typical]
            title.append(left)
            headers = []
            groups = []
            section = []
            continue
        if len(band) == 1 and (
            layout.is_heading(left)
            or (
                not layout.is_numeric(left)
                and left.text.endswith(".")
                and len(left.text) < 42
                and left.x < int(page.get("width")) * 0.25
            )
        ):
            section = [left]
            groups = []
            continue
        # Multi-row column headers, including a parent centered above child columns.
        if len(band) >= 2 and (
            re.fullmatch(
                r"model(?: name| number| no\.?)?|型号|sku|product",
                left.text.strip(" :"),
                re.I,
            )
            or all(b.bold and not re.match(r"^\d+(?:[.,]\d+)?$", b.text) for b in band)
            and any(re.search(r"[A-Za-z]+\S*\d", b.text) for b in band[1:])
        ):
            h = band[1:]
            parents = []
            if (
                i
                and len(bands[i - 1]) >= 2
                and all(b.bold for b in bands[i - 1])
                and left.y - bands[i - 1][0].y < 3 * left.h
            ):
                parents = [b for b in bands[i - 1] if b.x > left.x + left.w]
            headers = []
            for child in h:
                center = child.x + child.w / 2
                parent = min(
                    parents, key=lambda b: abs(b.x + b.w / 2 - center), default=None
                )
                headers.append(([parent] if parent else []) + [child])
            groups = []
            section = []
            continue
        if headers:
            boundary = min(h[-1].x for h in headers) - typical
            labels = [b for b in band if b.x < boundary]
            if not labels:
                continue
            field = labels[-1]
            groups = [g for g in groups if g.x < field.x - typical]
            for group in labels[:-1]:
                groups = [g for g in groups if g.x < group.x - typical] + [group]
            for b in band[len(labels) :]:
                near = [h for h in headers if h[-1].alignment(b) <= max(6, typical)]
                if len(near) == 1 and layout.is_numeric(b):
                    overrides[(b.x, b.y)] = near[0] + groups + [field]
        if (
            len(band) == 2
            and not layout.is_numeric(left)
            and layout.is_numeric(band[1])
            and len(left.text) < 60
        ):
            overrides.setdefault((band[1].x, band[1].y), [left])
        for b in band:
            overrides.setdefault((b.x, b.y), None)
            overrides[(b.x, b.y)] = (title + section, overrides[(b.x, b.y)])
    for r in spatial.anchored(page, words):
        b = layout.Box(**r["box"])
        prefix, specific = overrides.get((b.x, b.y), ([], None))
        anchors = specific or [layout.Box(**x) for x in r["anchors"]]
        seen = set()
        context = []
        for a in prefix + anchors:
            if (a.x, a.y) not in seen and a.text != b.text:
                seen.add((a.x, a.y))
                context.append(a)
        yield layout.record(b, context, "scoped" if specific else r["kind"])


def parse(path):
    raw = Path(path).read_bytes()

    def xml(*args):
        data = subprocess.run(
            args, input=raw, capture_output=True, timeout=60, check=True
        ).stdout
        return ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", data))

    pages = xml(
        "pdftohtml",
        "-xml",
        "-i",
        "-hidden",
        "-zoom",
        "1",
        "-stdout",
        str(Path(path).resolve()),
    ).findall("page")
    words = xml("pdftotext", "-bbox", "-", "-").findall(".//{*}page")
    rows = []
    for p, (page, word) in enumerate(zip(pages, words, strict=True), 1):
        for r in scoped(page, list(spatial.word_boxes(word))):
            rows.append(dict(id=len(rows) + 1, page=p, **r))
    if Path(path).read_bytes() != raw:
        raise ValueError("PDF changed")
    return dict(sha256=hashlib.sha256(raw).hexdigest(), rows=rows)
