"""Exploratory second pass. Geometry only, no brand catalogue or question inputs."""

from pathlib import Path
from guard import layout as v1
import hashlib, subprocess, re, sys, json
from xml.etree import ElementTree as ET


def word_boxes(page):
    for node in page.iter():
        if node.tag.endswith("word") and node.text:
            x, y, x2, y2 = [
                round(float(node.get(k))) for k in ("xMin", "yMin", "xMax", "yMax")
            ]
            yield v1.Box(x, y, x2 - x, y2 - y, node.text)


def dense(bands, words):
    # Learn recurring numeric column tracks first, then recover even a single
    # merged header span from individual word boxes above those tracks.
    links = {}
    for i, band in enumerate(bands):
        if len(band) < 5 or not all(v1.is_numeric(b) for b in band[1:]):
            continue
        tracks = [b.x + b.w / 2 for b in band[1:]]
        pitch = min(b - a for a, b in zip(tracks, tracks[1:]))
        if pitch < 10:
            continue

        def align(row):
            return len(row) == len(band) and all(
                abs(c.x + c.w / 2 - x) < pitch * 0.25 for c, x in zip(row[1:], tracks)
            )

        if not any(align(r) for j, r in enumerate(bands) if j != i):
            continue
        for head in reversed(bands[:i]):
            if head[0].x > tracks[0] or band[0].y - head[0].y > 480:
                continue
            tokens = [
                w
                for w in words
                if abs(w.y + w.h / 2 - head[0].y - head[0].h / 2)
                <= max(head[0].h * 0.48, 3)
                and re.fullmatch(r"(?=[A-Za-z])(?=[\w./-]*\d)[\w./-]{3,}", w.text)
                and w.x + w.w / 2 > tracks[0] - 0.4 * pitch
            ]
            tokens.sort(key=lambda w: w.x)
            if len(tokens) != len(tracks) or len({w.text for w in tokens}) != len(
                tokens
            ):
                continue
            if all(
                abs(w.x + w.w / 2 - x) < 0.32 * pitch for w, x in zip(tokens, tracks)
            ):
                links[i] = tokens
                break
    return links


def pair_table(bands):
    """Require a recurring left label and a recurring right-column edge."""
    candidates = {}
    for i, band in enumerate(bands):
        if len(band) != 2:
            continue
        left, right = band
        if (
            v1.is_numeric(left)
            or right.x - left.x - left.w < max(10, left.h)
            or not re.search(r"[A-Za-z]", left.text)
        ):
            continue
        close = [
            r
            for r in bands
            if len(r) == 2
            and abs(r[0].x - left.x) < 5
            and min(abs(r[1].x - right.x), abs(r[1].x + r[1].w - right.x - right.w)) < 6
            and abs(r[0].y - left.y) < 170
        ]
        if len(close) >= 3:
            candidates[i] = [left]
    for i, pair in candidates.items():
        left, right = bands[i]
        center = (left.x + right.x + right.w) / 2
        for row in reversed(bands[:i]):
            if len(row) != 1:
                continue
            b = row[0]
            if (
                b.y >= left.y
                or len(b.text) > 32
                or not re.fullmatch(r"(?=.*[A-Za-z])(?=.*\d)[\w./-]+", b.text)
            ):
                continue
            if abs(b.x + b.w / 2 - center) < max(30, (right.x - left.x) * 0.15):
                pair.insert(0, b)
                break
    return candidates


def anchored(page, words):
    bands = [[b for b in band if b.w > 0] for band in v1.rows(page)]
    bands = [band for band in bands if band]
    regular = v1.grids(bands)
    tracks = dense(bands, words)
    pairs = pair_table(bands)
    titles = []
    for i, band in enumerate(bands):
        heads = tracks.get(i) or regular.get(i)
        # A table header should not itself be a measurement. Reject paragraph
        # columns with long prose and tables with overlapping data/header text.
        if heads and (
            i in tracks or all(not v1.is_numeric(h) and len(h.text) < 44 for h in heads)
        ):
            for h, b in zip(heads, band[1:]):
                yield v1.record(b, [h, band[0]], "table")
            continue
        if i in pairs and v1.is_numeric(band[1]):
            yield v1.record(band[1], pairs[i], "pair")
            continue
        for n, b in enumerate(band):
            if v1.is_heading(b):
                titles = [t for t in titles if abs(t.x - b.x) > max(4, b.h * 1.6)]
                titles.append(b)
            if not v1.is_numeric(b):
                continue
            owners = [
                t
                for t in titles
                if 0 < b.y - t.y <= max(17 * t.h, 100)
                and -4 <= b.x - t.x <= max(16, 2 * t.h)
            ]
            anchors = owners[-1:]
            if (
                len(band) == 2
                and n == 1
                and not v1.is_numeric(band[0])
                and len(band[0].text) < 55
                and re.match(r"^[<≥>≈±~\-]?\s*\d", b.text)
                and b.x - band[0].x < 0.42 * int(page.get("width"))
            ):
                anchors = [band[0]]
            yield v1.record(b, anchors, "section" if anchors else "plain")


def parse(path, model):
    def xml(cmd):
        data = subprocess.run(cmd, check=True, capture_output=True, timeout=60).stdout
        return ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", data))

    file = str(path.resolve())
    raw = path.read_bytes()
    pages = xml(
        ["pdftohtml", "-xml", "-i", "-hidden", "-zoom", "1", "-stdout", file]
    ).findall("page")
    tokens = xml(["pdftotext", "-bbox", file, "-"]).findall(".//{*}page")
    entries = []
    sizes = {}
    for page, bbox in zip(pages, tokens, strict=True):
        p = int(page.get("number"))
        sizes[str(p)] = [int(page.get("width")), int(page.get("height"))]
        for r in anchored(page, list(word_boxes(bbox))):
            entries.append(dict(id=len(entries) + 1, page=p, **r))
    if not entries:
        raise ValueError("没有数字文本")
    if path.read_bytes() != raw:
        raise ValueError("文件在解析时已更改")
    return dict(
        model=model, sha256=hashlib.sha256(raw).hexdigest(), pages=sizes, rows=entries
    )


if __name__ == "__main__":
    print(
        json.dumps(parse(Path(sys.argv[1]), sys.argv[2]), ensure_ascii=False, indent=2)
    )
