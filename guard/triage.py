"""Explain review priority. Only the published single-value claim format is parsed."""

from decimal import Decimal, InvalidOperation
import re

VALUE = re.compile(r"为\s*(-?\d+(?:\.\d+)?)\s*([A-Za-z°µ%克千年转/分钟]+)[。.]?$")


class ReviewQueue:
    """One document revision at a time. No gold data, field ids or future rows."""

    def __init__(self):
        self.values = {}

    def reason(self, claim, answer):
        label, route = answer["label"], answer["route"]
        if label not in ("match", "conflict"):
            return "补证或重试"
        if label == "conflict":
            return "核查冲突"
        if route == "scalar":
            return "复核选行及条件"
        if route != "visual":
            return "核查检索原文"
        match = VALUE.search(claim.strip())
        if not match:
            return "无法核对数值"
        key = (claim.strip()[: match.start()], match[2])
        claimed = Decimal(match[1])
        seen = self.values.setdefault(key, set())
        seen.add(claimed)
        try:
            value = Decimal(answer.get("number") or "")
        except InvalidOperation:
            return "无法核对数值"
        if not value.is_finite() or value != claimed:
            return "一致但数值矛盾"
        if len(seen) > 1:
            return "同一字段多值获通过"
        return "视觉一致仍需核原页"


def replay(rows):
    """Replay a single arm in batch order, retaining first occurrence only."""
    queues, seen = {}, {}
    for r in sorted(rows, key=lambda r: int(r["batch"])):
        k = (r["product"], r["claim"])
        if k in seen:
            for name in ("gold", "target", "label", "route", "number", "field"):
                if r[name] != seen[k][name]:
                    raise ValueError(f"inconsistent repeat {k} {name}")
            continue
        queue = queues.setdefault(k[0], ReviewQueue())
        seen[k] = dict(r, reason=queue.reason(k[1], r))
    return list(seen.values())


def policies(rows):
    # Never treat a routed claim as corrected. Count errors left outside the queue.
    visual = [r for r in rows if r["route"] == "visual" and r["label"] == "match"]
    urgent = [r for r in visual if r["reason"] != "视觉一致仍需核原页"]
    return {
        "数值矛盾": [r for r in visual if r["reason"] == "一致但数值矛盾"],
        "矛盾或多值等": urgent,
        "全部视觉一致": visual,
        "全部非直接比较": [r for r in rows if r["route"] != "scalar"],
    }


def compare_orders(pool, selected):
    """Compare equal-size queues after fixing predictions and chronological flags."""

    def hits(rows):
        return sum(r["gold"] != "match" for r in rows)

    n = len(selected)
    if n > len(pool):
        raise ValueError("review budget exceeds pool")
    return dict(
        n=n,
        errors=hits(selected),
        forward=hits(pool[:n]),
        reverse=hits(pool[len(pool) - n :]),
        expected=round(n * hits(pool) / len(pool), 2) if pool else 0,
    )
