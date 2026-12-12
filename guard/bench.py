"""Run from repository root with python -m guard.bench [--model] [--hybrid]."""

import json, os, sys, urllib.request, statistics
from pathlib import Path
from itertools import zip_longest
from guard.audit import Library, ROOT

LIB = Library()
QS = json.loads((ROOT / "guard/checks.json").read_text(encoding="utf8"))


def ask(q, rows):
    payload = {
        "model": "lab4-qwen2.5-1.5b:latest",
        "stream": False,
        "format": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "label": {"type": "string", "enum": ["match", "conflict", "unknown"]},
            },
            "required": ["reason", "label"],
        },
        "options": {"num_ctx": 12288, "num_predict": 170, "temperature": 0},
        "messages": [
            {
                "role": "system",
                "content": "审核产品参数。只用所给材料。检查型号、条件、模式和数值，资料不足或条件缺失为 unknown，明确支持为 match，明确冲突为 conflict。先用一句话说明，再返回判断。",
            },
            {
                "role": "user",
                "content": "\n".join(r["text"] for r in rows) + "\n待审核文案：" + q,
            },
        ],
    }
    req = urllib.request.Request(
        os.environ.get("SPECGUARD_OLLAMA", "http://127.0.0.1:11434") + "/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as res:
        r = json.load(res)
    return dict(
        label=json.loads(r["message"]["content"])["label"]
        if r["done_reason"] == "stop"
        else "truncated",
        tokens=r["prompt_eval_count"],
        ms=round(r["total_duration"] / 1e6),
    )


def main():
    records = []
    for i, (q, label, *anchors) in enumerate(QS):
        base = LIB.index.search(q, 5, max_per_document=2)["candidates"]
        checks = LIB.check(q, hybrid="--hybrid" in sys.argv)
        if "--hybrid" in sys.argv:
            assert all("RRF" in x["mode"] for x in checks)
        rows = []
        for group in zip_longest(*(x["candidates"] for x in checks)):
            for x in group:
                if x is not None and x not in rows:
                    rows.append(x)
        rows = rows[:5]

        def hits(rs):
            return (
                all(any(a in r["text"] for r in rs) for a in anchors)
                if anchors[0]
                else None
            )

        pred = next(
            v
            for v in ("conflict", "unknown", "match")
            if any(x["verdict"] == v for x in checks)
        )
        record = dict(
            q=q,
            expected=label,
            fields=pred,
            base=hits(base),
            rerank=hits(rows),
            mode=checks[0]["mode"],
        )
        if "--model" in sys.argv:
            for mode, evidence in [("full", LIB.all), ("bm25", base), ("guard", rows)]:
                record[mode] = ask(q, evidence)
        print(i + 1, record, flush=True)
        records.append(record)
    out = {k: sum(r[k] is True for r in records) for k in ["base", "rerank"]}
    out["grounded"] = sum(r["base"] is not None for r in records)
    out["fields"] = sum(r["fields"] == r["expected"] for r in records)
    if "--model" in sys.argv:
        for k in ["full", "bm25", "guard"]:
            out[k] = dict(
                correct=sum(r[k]["label"] == r["expected"] for r in records),
                median_tokens=statistics.median(r[k]["tokens"] for r in records),
                median_ms=statistics.median(r[k]["ms"] for r in records),
            )
    print(out)
    Path("tmp").mkdir(exist_ok=True)
    Path("tmp/guard-bench.json").write_text(
        json.dumps(dict(summary=out, records=records), ensure_ascii=False, indent=2),
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
