"""Recover page-local section, row and column anchors from Poppler text geometry."""

from dataclasses import dataclass, asdict
from pathlib import Path
import hashlib, json, re, subprocess, sys
import xml.etree.ElementTree as ET


@dataclass
class Box:
    x: int
    y: int
    w: int
    h: int
    text: str
    bold: bool = False

    def alignment(self, b):
        return min(
            abs(self.x - b.x),
            abs(self.x + self.w / 2 - b.x - b.w / 2),
            abs(self.x + self.w - b.x - b.w),
        )


def rows(page):
    words = []
    for t in page.findall("text"):
        s = " ".join("".join(t.itertext()).split())
        if s:
            words.append(
                Box(
                    *(int(t.get(a)) for a in ("left", "top", "width", "height")),
                    s,
                    t.find("b") is not None,
                )
            )
    bands = []
    for b in sorted(words, key=lambda a: a.y + a.h / 2):
        if not bands or abs(
            (b.y + b.h / 2) - (bands[-1][0].y + bands[-1][0].h / 2)
        ) > 0.38 * max(b.h, bands[-1][0].h):
            bands.append([])
        bands[-1].append(b)
    for band in bands:
        cells = []
        for b in sorted(band, key=lambda a: a.x):
            if cells:
                a = cells[-1]
                gap = b.x - a.x - a.w
                if gap < 0.84 * max(a.h, b.h):
                    if (b.text, b.x) == (a.text, a.x):
                        continue
                    a.w = max(a.w, b.x + b.w - a.x)
                    a.h = max(a.y + a.h, b.y + b.h) - min(a.y, b.y)
                    a.y = min(a.y, b.y)
                    a.text += (
                        " "
                        if gap > 0 or not b.text.startswith((",", ".", ":", ")"))
                        else ""
                    ) + b.text
                    a.bold = a.bold and b.bold
                    continue
            cells.append(b)
        yield cells


def is_numeric(b):
    return bool(re.search(r"\d", b.text))


def is_heading(b):
    return (
        not is_numeric(b)
        and len(b.text) < 68
        and bool(re.search(r"[a-zA-Z\u4e00-\u9fff]", b.text))
        and (b.text.endswith((":", "：")) or (b.bold and not is_numeric(b)))
    )


def grids(bands):
    """Accept a header only when at least two rows agree on column alignment."""
    used = {}
    for i, head in enumerate(bands[:-2]):
        if i in used or len(head) < 2:
            continue
        body = []
        for j in range(i + 1, len(bands)):
            row = bands[j]
            if len(row) < 3 or len(head) not in (len(row), len(row) - 1):
                break
            if row[0].y - bands[j - 1][0].y > 3.3 * max(row[0].h, bands[j - 1][0].h):
                break
            if sum(map(is_numeric, row[1:])) < 2:
                break
            headers = head[-len(row) + 1 :]
            if any(
                a.alignment(b) > max(6, 1.6 * b.h) for a, b in zip(headers, row[1:])
            ):
                break
            if any(not re.search(r"[^\W\d_]", a.text) for a in headers):
                break
            if sum(bool(re.match(r"^\d", a.text)) for a in headers) >= 2:
                break
            body.append((j, headers))
        if len(body) >= 2:
            used.update(body)
    return used


def anchored(page):
    bands = list(rows(page))
    grid = grids(bands)
    headings = []
    for i, band in enumerate(bands):
        if i in grid:
            for col, b in zip(grid[i], band[1:]):
                yield record(b, [col, band[0]], "table")
            continue
        for n, b in enumerate(band):
            if is_heading(b):
                headings = [a for a in headings if abs(a.x - b.x) > max(4, b.h * 1.6)]
                headings.append(b)
            if not is_numeric(b):
                continue
            # Reject title inheritance across columns, wide gaps and page boundaries.
            titles = [
                a
                for a in headings
                if 0 < b.y - a.y <= max(17 * a.h, 100)
                and -4 <= b.x - a.x <= max(16, 2 * a.h)
            ]
            anchors = titles[-1:]
            if (
                n == 1
                and len(band) == 2
                and not is_numeric(band[0])
                and len(band[0].text) < 55
                and re.match(r"^[<≥>≈±~\-]?\s*\d", b.text)
            ):
                left = band[0]
                if left.x + left.w < b.x and b.x - left.x < 0.42 * int(
                    page.get("width")
                ):
                    anchors = [left]
            yield record(b, anchors, "section" if anchors else "plain")


def record(b, anchors, kind):
    return dict(
        kind=kind,
        box=asdict(b),
        anchors=[asdict(x) for x in anchors],
        text=" | ".join(x.text for x in [*anchors, b]),
    )


def parse(path, model):
    raw = path.read_bytes()
    result = subprocess.run(
        [
            "pdftohtml",
            "-xml",
            "-i",
            "-hidden",
            "-zoom",
            "1",
            "-stdout",
            str(path.resolve()),
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )
    root = ET.fromstring(result.stdout)
    entries = []
    pages = {}
    for page in root.findall("page"):
        p = int(page.get("number"))
        pages[str(p)] = [int(page.get("width")), int(page.get("height"))]
        for r in anchored(page):
            entries.append(dict(page=p, id=len(entries) + 1, **r))
    if not entries:
        raise ValueError("没有可定位的数字文本，扫描件需要 OCR")
    return dict(
        model=model, sha256=hashlib.sha256(raw).hexdigest(), pages=pages, rows=entries
    )


if __name__ == "__main__":
    print(
        json.dumps(parse(Path(sys.argv[1]), sys.argv[2]), ensure_ascii=False, indent=2)
    )
