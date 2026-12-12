"""Pair model responses with independent structured decisions, export offline evidence."""

import csv, json, sys
from pathlib import Path
from dataclasses import asdict
from guard.specs import facts, review, parse, normalize
from guard.category_bench import dataset, HERE
from guard.manuals import ROOT


def load_answers(path, cases):
    data = {}
    for line in path.read_text(encoding="utf8").splitlines():
        r = json.loads(line)
        k = (r["source"], r["claim"], r["arm"])
        if k in data:
            raise ValueError(k)
        data[k] = r
    if len(data) != 2 * len(cases):
        raise ValueError(path)
    return data


def combined(folder, run):
    allrows = []
    products = {}
    for group, prefix in (
        ("categories", "cat"),
        ("transfer", "hold"),
        ("unseen", "final"),
    ):
        sources, cases, docs = dataset(folder, group)
        models = {
            m: load_answers(run / (prefix + m) / "answers.jsonl", cases)
            for m in ("15", "4")
        }
        index = {k: list(facts(d)) for k, d in docs.items()}
        products.update(
            {
                k: dict(**sources[k], facts=[asdict(f) for f in v])
                for k, v in index.items()
            }
        )
        for case in cases:
            key, claim = case["source"], case["claim"]
            check = review(index[key], claim)
            row = dict(group=group, **case, rule=check["label"], reason=check["reason"])
            for model, items in models.items():
                for arm in ("full", "top2"):
                    r = items[key, claim, arm]
                    if any(r[a] != case[a] for a in case):
                        raise ValueError(case)
                    col = "m" + model + arm
                    row[col] = r["label"]
                    row[col + "_ms"] = r["ms"]
                    row[col + "_tokens"] = r["tokens"]
            row["fallback"] = row["m4full"] if row["rule"] == "unknown" else row["rule"]
            row["ref"] = check.get("reference")
            if row["ref"]:
                _, _, value, unit = parse(claim)
                row["input"] = str(
                    normalize(value, unit)[0] / normalize("1", row["ref"]["unit"])[0]
                )
            else:
                row["input"] = None
            allrows.append(row)
    return dict(rows=allrows, products=products)


def export(folder, run):
    data = combined(folder, run)
    rows = data["rows"]
    with (run / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f, [k for k in rows[0] if k not in ["ref", "anchor"]], extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)
    for group in ("categories", "transfer", "unseen"):
        a = [r for r in rows if r["group"] == group]
        for arm in ("m15full", "m15top2", "m4full", "m4top2", "rule", "fallback"):
            print(
                group,
                arm,
                "correct, false approvals, review, correct decisive",
                sum(r["gold"] == r[arm] for r in a),
                sum(r["gold"] != "match" and r[arm] == "match" for r in a),
                sum(r[arm] in ("unknown", "invalid") for r in a),
                sum(r["gold"] == r[arm] != "unknown" for r in a),
            )
    html = (HERE / "category_report.html").read_text(encoding="utf8")
    (run / "category-review.html").write_text(
        html.replace(
            "/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
        ),
        encoding="utf8",
    )


if __name__ == "__main__":
    export(Path(sys.argv[1]), ROOT / ".runtime")
