"""Build a private offline review page. Contains manual text. Never publish the HTML."""

import csv
import json
import statistics
from guard.manuals import ROOT, library
from guard.manual_bench import HERE, hit


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def summary(rows):
    assert len(rows) == 32 and len({(r["model"], r["claim"]) for r in rows}) == 32
    return [
        sum(r["label"] == r["gold"] for r in rows),
        sum(r["label"] == "match" and r["gold"] != "match" for r in rows),
        sum(r["label"] == "invalid" for r in rows),
        sum(int(r["tokens"]) for r in rows),
        statistics.median(int(r["ms"]) for r in rows),
    ]


def generate():
    root = ROOT / ".runtime"
    docs = library(root / "mic/index")
    chunks = {
        r["id"]: {k: v for k, v in r.items() if k != "vec"}
        for d in docs.values()
        for r in d["rows"]
    }
    runs = [read(root / name / "results.csv") for name in ["mic", "mic_reason"]]
    rank = read(root / "mic/ranks.csv")
    arms = ["all", "single", "top2"]
    stats = [
        [summary([r for r in run if r["arm"] == arm]) for arm in arms] for run in runs
    ]
    cases = []
    for c in runs[0]:
        if c["arm"] != "top2":
            continue

        def same(r):
            return all(c[k] == r[k] for k in ["model", "claim"])

        evidence = next((i for i, r in chunks.items() if hit(c, r)), None)
        order = next(filter(same, rank), None)
        if order:
            assert (int(order["scoped_rank"]) <= 2) == bool(int(c["covered"]))
        cases.append(
            dict(
                **c,
                reference=evidence,
                source=docs[c["model"]]["source"],
                rank=order,
                runs=[{r["arm"]: r for r in run if same(r)} for run in runs],
            )
        )
    cases.sort(key=lambda r: (r["model"], r["claim"]))
    data = json.dumps(
        dict(cases=cases, stats=stats, chunks=chunks), ensure_ascii=False
    ).replace("<", r"\u003c")
    html = (
        (HERE / "manual_report.html")
        .read_text(encoding="utf8")
        .replace("/*DATA*/null", data)
    )
    (root / "manual-review.html").write_text(html, encoding="utf8")


if __name__ == "__main__":
    generate()
