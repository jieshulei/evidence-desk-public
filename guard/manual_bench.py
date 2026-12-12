"""python -m guard.manual_bench tmp/manuals"""

import csv
import json
from pathlib import Path
import random
import sys
from time import perf_counter

from guard.manuals import build, judge, search, ROOT, MODEL, EMBED, api

HERE = Path(__file__).parent


def run(folder, output, reason=True):
    sources = json.loads((HERE / "manual_sources.json").read_text())
    with (HERE / "manual_cases.tsv").open(encoding="utf8") as handle:
        cases = list(csv.DictReader(handle, delimiter="\t"))
    start = perf_counter()
    docs = {
        m: build(
            folder / (m + ".pdf"), m, source["url"], output / "index", source["sha256"]
        )
        for m, source in sources.items()
    }
    build_sec = round(perf_counter() - start, 2)
    rows = [r for d in docs.values() for r in d["rows"]]
    meta = dict(
        reason=reason,
        build_sec=build_sec,
        chunks=len(rows),
        models={
            m["name"]: m["digest"]
            for m in api("tags")["models"]
            if m["name"] in (MODEL, EMBED)
        },
    )
    print(meta, flush=True)
    (output / "meta.json").write_text(json.dumps(meta))
    for c in cases:
        if c["gold"] != "unknown" and not any(hit(c, r) for r in rows):
            raise ValueError(c)
    judge("warmup", "warmup", rows[:1], reason)
    random.Random(42).shuffle(cases)
    with (output / "results.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = None
        for i, c in enumerate(cases):
            model, claim = c["model"], c["claim"]
            target = docs[model]["rows"]
            arms = ["all", "single", "top2"]
            for arm in arms[i % 3 :] + arms[: i % 3]:
                t = perf_counter()
                ctx = (
                    rows
                    if arm == "all"
                    else target
                    if arm == "single"
                    else search(docs, claim, model)
                )
                retrieval_ms = round((perf_counter() - t) * 1000)
                ans = judge(model, claim, ctx, reason)
                elapsed = round((perf_counter() - t) * 1000)
                evidence = {r["id"] for r in ctx if hit(c, r)}
                result = dict(
                    **c,
                    arm=arm,
                    **ans,
                    ms=elapsed,
                    retrieval_ms=retrieval_ms,
                    covered=int(bool(evidence)),
                    cited=int(ans["citation"] in evidence),
                    selected=" ".join(r["id"] for r in ctx) if arm == "top2" else arm,
                )
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=list(result))
                    writer.writeheader()
                writer.writerow(result)
                f.flush()
                print(i, arm, ans, elapsed, flush=True)


def hit(c, r):
    return (
        r["model"] == c["model"]
        and r["page"] == int(c["page"])
        and c["anchor"] in r["text"]
    )


if __name__ == "__main__":
    run(
        Path(sys.argv[1]),
        Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / ".runtime/mic_reason",
        "--short" not in sys.argv[3:],
    )
