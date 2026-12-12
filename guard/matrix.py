"""Follow-up for ruled, merged row groups and repeated numeric column tracks."""

import re, subprocess
from pathlib import Path
from xml.etree import ElementTree as ET
import numpy as np
import pypdfium2 as pdf
from guard import scoped, layout
from guard.scope_mask import select

IDENTIFIER = re.compile(
    r"(?<![A-Za-z0-9-])(?=[A-Za-z0-9-]*\d{2})[A-Za-z][A-Za-z0-9-]{5,}(?![A-Za-z0-9-])"
)


def columns(bands):
    """Require at least two aligned body rows below a row of physical units."""
    for i, line in enumerate(bands[:-2]):
        if len(line) < 3 or not all(
            b.text.casefold() in {u.casefold() for u in scoped.UNITS} for b in line
        ):
            continue
        tracks = [b.x + b.w / 2 for b in line]
        pitch = min(np.diff(tracks))
        if pitch < 10:
            continue
        heads = [[unit] for unit in line]
        for prev in reversed(bands[:i]):
            if line[0].y - prev[0].y > 8 * line[0].h:
                break
            for b in prev:
                center = b.x + b.w / 2
                if b.w > pitch * 1.2 or layout.is_numeric(b):
                    continue
                near = [
                    j for j, x in enumerate(tracks) if abs(x - center) < 0.45 * pitch
                ]
                if len(near) == 1:
                    heads[near[0]].insert(0, b)
        block = {}
        for band in bands[i + 1 :]:
            if not IDENTIFIER.search(band[0].text) or len(band) <= len(tracks):
                break
            body = band[-len(tracks) :]
            if any(
                abs(b.x + b.w / 2 - x) > 0.35 * pitch or not layout.is_numeric(b)
                for b, x in zip(body, tracks)
            ):
                break
            for b, h in zip(body, heads):
                if len(h) >= 2:
                    block[b.x, b.y] = [band[0], *h]
        if len(block) >= 2 * len(tracks):
            yield from block.items()


def ruled_groups(bands, gray, scale):
    """Only infer boundaries where thin horizontal rules bracket a centered stub."""
    for band in bands:
        b = band[0]
        if not b.bold or layout.is_numeric(b) or len(b.text) > 30 or b.w < 12:
            continue
        x = int((b.x + b.w / 2) * scale)
        half = int(min(12, b.w / 2) * scale)
        if x < half or x + half >= gray.shape[1]:
            continue
        dark = (gray[:, x - half : x + half] < 190).mean(axis=1) > 0.95
        edges = np.flatnonzero(dark & ~np.roll(dark, 1)) / scale
        up = edges[edges < b.y]
        down = edges[edges > b.y + b.h]
        if not len(up) or not len(down):
            continue
        lo, hi = up[-1], down[0]
        if hi - lo < 3 * b.h or abs(lo + hi - 2 * b.y - b.h) > 0.3 * (hi - lo):
            continue
        yield b, lo, hi


def staggered(bands):
    """Infer column positions from a repeated numeric body, not header baselines."""

    def center(b):
        return b.x + b.w / 2

    i = 0
    while i < len(bands) - 1:
        start = i
        r = bands[i]
        i += 1
        if (
            len(r) < 4
            or not IDENTIFIER.search(r[0].text)
            or not all(layout.is_numeric(b) for b in r[1:])
        ):
            continue
        xs = list(map(center, r[1:]))
        pitch = min(np.diff(xs))
        if pitch < 12:
            continue
        while (
            i < len(bands)
            and len(bands[i]) == len(r)
            and IDENTIFIER.search(bands[i][0].text)
            and all(
                abs(center(b) - x) < pitch * 0.28 and layout.is_numeric(b)
                for b, x in zip(bands[i][1:], xs)
            )
        ):
            i += 1
        if i - start < 2:
            continue
        above = [
            b for band in bands[:start] for b in band if 0 < r[0].y - b.y <= 7 * r[0].h
        ]
        for j, x in enumerate(xs, 1):
            heads = [
                b
                for b in above
                if abs(center(b) - x) < pitch * 0.42
                and b.w < pitch * 1.1
                and not layout.is_numeric(b)
            ]
            if len(heads) < 2 or not re.fullmatch(r"\(.+\)", heads[-1].text):
                continue
            for band in bands[start:i]:
                yield (band[j].x, band[j].y), [band[0], *heads]


def parse(path, *, infer_tracks=False):
    path = Path(path)
    doc = scoped.parse(path)
    xml = subprocess.check_output(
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
        timeout=60,
    )
    pages = ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", xml)).findall(
        "page"
    )
    with pdf.PdfDocument(str(path)) as source:
        for p, page in enumerate(pages, 1):
            bands = list(layout.rows(page))
            overrides = dict(columns(bands))
            if infer_tracks:
                overrides.update(staggered(bands))
            layer = source[p - 1]
            if layer.get_width() * layer.get_height() > 3000000:
                raise ValueError("page too large")
            gray = np.array(layer.render(scale=3).to_pil().convert("L"))
            groups = list(ruled_groups(bands, gray, 3))
            for r in doc["rows"]:
                if r["page"] != p:
                    continue
                box = layout.Box(**r["box"])
                heads = overrides.get((box.x, box.y))
                if heads:
                    r.update(layout.record(box, heads, "matrix"))
                elif r["kind"] == "scoped" and r["anchors"]:
                    field = r["anchors"][-1]
                    for b, lo, hi in groups:
                        if lo < box.y + box.h / 2 < hi and b.x + b.w < field["x"]:
                            anchors = [
                                layout.Box(**a)
                                for a in r["anchors"][:-1]
                                if abs(a["x"] - b.x) > 4
                            ]
                            r.update(
                                layout.record(
                                    box, anchors + [b, layout.Box(**field)], "ruled"
                                )
                            )
                            break
    if scoped.hashlib.sha256(path.read_bytes()).hexdigest() != doc["sha256"]:
        raise ValueError("PDF changed")
    return doc


def review(doc, model, claim, *, infer_tracks=False, selector=select):
    codes = set(IDENTIFIER.findall(claim.casefold()))
    rows = doc["rows"]
    if codes:
        rows = [
            r
            for r in rows
            if r["kind"] in ("matrix", "ruled", "scoped", "table")
            and codes.issubset(
                set(
                    IDENTIFIER.findall(
                        " ".join(b["text"] for b in r["anchors"]).casefold()
                    )
                )
            )
        ]
    if not rows:
        return dict(
            claim=claim,
            checked="unknown",
            reason="无法确认型号",
            row=None,
            call=None,
            review_required=True,
        )
    result = selector(rows, model, claim)
    if (
        result["row"]
        and result["row"]["kind"] == "matrix"
        and result["checked"] == "unknown"
    ):
        # Preserve source text. Treat capitalization differences as aliases only
        # when every matching unit has the same conversion factor.
        r = result["row"]
        unit = r["anchors"][-1]["text"]
        if infer_tracks:
            unit = unit.strip("() ")
            unit = {"amps": "A", "volts dc": "V", "watts": "W"}.get(
                unit.casefold(), unit
            )
        matches = [u for u in scoped.UNITS if u.casefold() == unit.casefold()]
        if len({scoped.UNITS[u] for u in matches}) == 1:
            normalized = dict(
                r, anchors=r["anchors"][:-1] + [dict(r["anchors"][-1], text=matches[0])]
            )
            result["checked"], result["reason"] = scoped.compare(claim, normalized)
    return result
