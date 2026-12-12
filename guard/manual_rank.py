"""Measure the effect of model filtering independently of generation."""

import csv
from guard.manuals import ROOT, library, search
from guard.manual_bench import HERE, hit


def ranks():
    docs = library(ROOT / ".runtime/mic/index")
    with (HERE / "manual_cases.tsv").open(encoding="utf8") as handle:
        for c in csv.DictReader(handle, delimiter="\t"):
            if c["gold"] == "unknown":
                continue
            results = search(docs, c["claim"], k=1000)
            named = search(docs, c["model"] + " " + c["claim"], k=1000)
            scoped = [r for r in results if r["model"] == c["model"]]

            def rank(rows):
                return next(i for i, r in enumerate(rows, 1) if hit(c, r))

            yield dict(
                model=c["model"],
                claim=c["claim"],
                first=results[0]["model"],
                global_rank=rank(results),
                named_rank=rank(named),
                scoped_rank=rank(scoped),
            )


if __name__ == "__main__":
    data = list(ranks())
    with (ROOT / ".runtime/mic/ranks.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
    for field in ("global_rank", "named_rank", "scoped_rank"):
        print(field, {k: sum(r[field] <= k for r in data) for k in [1, 2, 3, 4, 5]})
    print("wrong product first", sum(r["model"] != r["first"] for r in data))
