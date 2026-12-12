"""Bounded, deterministic extraction for supported English spec layouts."""

import re
from dataclasses import asdict, dataclass
from decimal import Decimal
import json
import sys
from pathlib import Path
from guard.manuals import extract


@dataclass(frozen=True)
class Fact:
    field: str
    condition: str
    value: str
    unit: str
    page: int
    evidence: str


def storage_lines(lines):
    """Reassemble wrapped headers and split parallel capacity/value cells."""
    pending = ""
    for line in lines:
        if pending:
            line = pending + " " + line
            pending = ""
        if re.fullmatch(
            r"Form factor|Operating temperature|Weight|Sequential read/write\d*|Endurance \(total bytes written\)\d*(?:\s+\S+)?",
            line,
            re.I,
        ):
            pending = line
            continue
        header = re.match(
            r"^(Sequential read/write|Endurance \(total bytes written\)|Weight)\d*",
            line,
        )
        cells = list(
            re.finditer(
                r"(?<![\d.])\d+(?:GB|TB)(?:\s*[-–]\s*\d+(?:GB|TB))?\s+–\s+(?:[\d,]+/[\d,]+MB/s|\d+TB|[\d.]+g)\b",
                line,
            )
        )
        if cells and (header or cells[0].start() == 0):
            for i, cell in enumerate(cells):
                value = re.sub(r"(?<=[GT]B)-(?=\d)", " – ", cell[0])
                yield (header[0] + " " if header and i == 0 else "") + value
        else:
            yield line


def facts(doc):
    pages = {}
    for r in doc["rows"]:
        pages.setdefault(r["page"], []).extend(r["text"].splitlines())
    form = ""
    for p, lines in pages.items():

        def fact(key, cond, val, unit, quote):
            return Fact(key, cond, val.replace(",", ""), unit, p, quote)

        text = " ".join(lines)
        for key, rx, unit in [
            ("阻抗", r"\bImpedance:\s*([\d.]+)\s*ohms?\b", "Ω"),
            ("电阻抗", r"Electrical impedance:\s*([\d.]+)\s*ohms?\b", "Ω"),
            ("推荐负载阻抗", r"Recommended load impedance:\s*([\d.]+)\s*ohms?\b", "Ω"),
            ("重量", r"\bWeight:\s*([\d.]+)\s*g\b", "g"),
            ("驱动单元直径", r"Driver size:\s*([\d.]+)\s*mm", "mm"),
            ("充电时间", r"Charging time:\s*([\d.]+)\s*(?:hrs?|hours?)\b", "h"),
            ("外置天线", r"(\d+) External Antennas", "根"),
        ]:
            for m in re.finditer(rx, text, re.I):
                if key == "阻抗" and re.search(
                    r"(electrical|load|input|output) $", text[: m.start()], re.I
                ):
                    continue
                if key == "重量" and re.search(
                    r"(net|package|gross|shipping) $", text[: m.start()], re.I
                ):
                    continue
                yield fact(key, "", m[1], unit, m[0])
        for m in re.finditer(
            r"(\d+)\s*×\s*(?:10/100/1000 Mbps|Gigabit) (WAN|LAN) Port", text
        ):
            yield fact(m[2] + "口", "", m[1], "个", m[0])
        for m in re.finditer(r"(\d+)\s*Mbps (?:on |\()([\d.]+)\s*GHz", text):
            yield fact("标称无线速率", m[2] + "GHz", m[1], "Mbps", m[0])
        for m in re.finditer(
            r"Dimensions \(W x D x H\):[^()]{0,60}\((\d+) × (\d+) × (\d+) mm\)", text
        ):
            for key, val in zip(("机身宽度", "机身深度", "机身高度"), m.groups()):
                yield fact(key, "", val, "mm", m[0])
        # Multi-column copy interleaves a short left-column fragment between lines.
        for m in re.finditer(
            r"(Music playtime|Talk time) with (?:BT (on|off) and (?:(?!ANC|hrs|playtime|Talk time).){0,100}?)?ANC (?:(?!ANC|hrs|playtime|Talk time).){0,90}?\b(on|off):\s*(?:(?!ANC|hrs|playtime|Talk time).){0,105}?Up to ([\d.]+) (?:hrs?|hours?)\b",
            text,
            re.I,
        ):
            flags = {"on": "开启", "off": "关闭"}
            cond = (
                ("蓝牙" + flags[m[2].lower()] + "、" if m[2] else "")
                + "降噪"
                + flags[m[3].lower()]
            )
            yield fact(
                "音乐播放最长" if m[1].lower().startswith("music") else "通话最长",
                cond,
                m[4],
                "h",
                m[0],
            )
        section = ""
        for line in storage_lines(lines):
            if m := re.search(r"Form factor (M\.2 \d{4})", line, re.I):
                form = m[1]
                section = ""
            if m := re.search(
                r"Operating Temperature:\s*-?\d+℃\s*~\s*(\d+)℃|Operating temperature\s+-?\d+°C~(\d+)°C",
                line,
                re.I,
            ):
                yield fact("工作温度上限", form, m[1] or m[2], "℃", m[0])
            if not form:
                continue
            if m := re.match(
                r"(Sequential read/write|Endurance \(total bytes written\)|Weight)\d*\s+(.+)",
                line,
            ):
                section = m[1]
                data = m[2]
                heading = line
            elif re.match(r"^\d+(?:GB|TB)\s+–", line) and section:
                data = line
            else:
                section = ""
                continue
            quote = line if line == heading else heading + " / " + line
            m = re.fullmatch(r"(\d+(?:GB|TB)) – (?:(\d+(?:GB|TB)) – )?(.+)", data)
            if not m:
                continue
            for capacity in filter(None, [m[1], m[2]]):
                cond = form + " " + capacity
                if section.startswith("Sequential") and (
                    v := re.fullmatch(r"([\d,]+)/([\d,]+)MB/s", m[3])
                ):
                    yield fact("顺序读取", cond, v[1], "MB/s", quote)
                    yield fact("顺序写入", cond, v[2], "MB/s", quote)
                if section.startswith("Endurance") and (
                    v := re.fullmatch(r"(\d+)TB", m[3])
                ):
                    yield fact("耐久度", cond, v[1], "TBW", quote)
                if section == "Weight" and (v := re.fullmatch(r"([\d.]+)g", m[3])):
                    yield fact("重量", cond, v[1], "g", quote)


UNITS = {
    "kg": ("g", 1000),
    "克": ("g", 1),
    "小时": ("min", 60),
    "h": ("min", 60),
    "分钟": ("min", 1),
    "厘米": ("mm", 10),
    "cm": ("mm", 10),
    "°C": ("℃", 1),
    "欧姆": ("Ω", 1),
}


def normalize(value, unit):
    u, factor = UNITS.get(unit, (unit, 1))
    return Decimal(value) * factor, u


def parse(claim):
    s = re.sub(r"\s+", "", claim).rstrip("。")
    if m := re.fullmatch(r"配有(\d+)个千兆(LAN|WAN)口", s):
        return m[2] + "口", "", m[1], "个"
    prefix = r"(?:(蓝牙(?:开启|关闭)、)?(降噪(?:开启|关闭))时|([\d.]+GHz)频段|(M\.2\d{4})版(\d+(?:GB|TB))?)?"
    m = re.fullmatch(
        prefix
        + r"(音乐播放最长|通话最长|充电时间|驱动单元直径|重量|阻抗|电阻抗|推荐负载阻抗|标称无线速率|外置天线|工作温度上限|机身[宽深高]度|顺序读取|顺序写入|耐久度)(?:标称|为|是)?(\d+(?:\.\d+)?)([a-zA-Z/Ω℃°克分钟小时根欧姆厘米]+)",
        s,
    )
    if not m:
        return None
    cond = "".join(m[i] or "" for i in (1, 2, 3))
    if m[4]:
        cond = ("M.2 " + m[4][3:] + " " + (m[5] or "")).strip()
    return m[6], cond, m[7], m[8]


def review(index, claim):
    parsed = parse(claim)
    if not parsed:
        return dict(label="unknown", reason="字段、条件或句式未支持")
    field, cond, val, unit = parsed
    matches = [f for f in index if f.field == field and f.condition == cond]
    if not matches:
        return dict(label="unknown", reason="无同字段同条件证据")
    if not all(re.fullmatch(r"\d+(?:\.\d+)?", f.value) for f in matches):
        return dict(label="unknown", reason="原文数值格式异常")
    values = {normalize(f.value, f.unit) for f in matches}
    if len(values) != 1:
        return dict(label="unknown", reason="同一条件存在不同值")
    number, u = normalize(val, unit)
    ref, ru = values.pop()
    if u != ru:
        return dict(label="unknown", reason="单位不兼容")
    return dict(
        label="match" if ref == number else "conflict",
        reference=asdict(matches[0]),
        reason=f"{field} · {cond or '通用'} · 文案 {number} {u}，资料 {ref} {ru}",
    )


def audit_doc(doc, claims, suggest=False):
    from guard.manuals import judge

    index = list(facts(doc))
    checks = []
    for q in claims:
        decision = review(index, q)
        if suggest and decision["label"] == "unknown":
            decision["suggestion"] = judge(doc["model"], q, doc["rows"])
        checks.append(dict(claim=q, **decision))
    return dict(
        model=doc["model"],
        sha256=doc["sha256"],
        facts=[asdict(f) for f in index],
        checks=checks,
    )


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("model")
    ap.add_argument("claims", nargs="*")
    ap.add_argument(
        "--suggest",
        action="store_true",
        help="Ask local Ollama about unresolved rows only",
    )
    args = ap.parse_args()
    doc = extract(args.file, args.model)
    print(
        json.dumps(
            audit_doc(doc, args.claims, args.suggest), ensure_ascii=False, indent=2
        )
    )
