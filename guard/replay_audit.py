"""Offline audit. The default path reads public files and never calls a model."""

import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
import argparse
from guard.triage import VALUE, replay, policies, compare_orders

ROOT = Path(__file__).resolve().parents[1]
ARMS = ("direct", "open", "desk")


def read(name):
    with (ROOT / "docs" / f"reuse-{name}.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        return list(csv.DictReader(f))


def verify_raw(raw, pdf):
    from guard.reuse_report import collect, stats

    for k, meta in json.loads(
        (ROOT / "guard/reuse_sources.json").read_text("utf8")
    ).items():
        assert (
            hashlib.sha256((pdf / (k + ".pdf")).read_bytes()).hexdigest()
            == meta["sha256"]
        ), k
    results, batches = collect(raw)
    for name, data in [
        ("results", results),
        ("batches", batches),
        ("summary", list(stats(batches))),
    ]:
        assert read(name) == [{k: str(v) for k, v in row.items()} for row in data], name
        print("raw OK", name, len(data))


def validate():
    rows = read("results")
    inputs, keys = [
        json.loads((ROOT / f"guard/reuse_{x}.json").read_text("utf8"))
        for x in ("queries", "keys")
    ]
    assert len(rows) == 1500 and len(inputs) == 5
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        seen = set()
        for doc, batches in inputs.items():
            assert len(batches) == 10
            for i, claims in enumerate(batches, 1):
                part = [
                    r for r in group if r["product"] == doc and int(r["batch"]) == i
                ]
                assert len(part) == len(claims) == 10
                for r, q, ref in zip(part, claims, keys[doc][i - 1], strict=True):
                    assert (q, ref["label"], ref["number"], str(ref["field"])) == (
                        r["claim"],
                        r["gold"],
                        r["target"],
                        r["field"],
                    )
                    assert int(r["duplicate"]) == ((doc, q) in seen)
                    seen.add((doc, q))
                    m = VALUE.search(q)
                    assert m, q
                    if r["target"] != "-":
                        assert (Decimal(m[1]) == Decimal(r["target"])) == (
                            r["gold"] == "match"
                        ), q
                    else:
                        assert r["gold"] == "unknown"
                    assert int(r["correct"]) == (r["gold"] == r["label"])
                    assert int(r["false_pass"]) == error(r)
    return rows


def error(r):
    return r["label"] == "match" and r["gold"] != "match"


def metrics(rows):
    return dict(
        n=len(rows),
        correct=sum(r["gold"] == r["label"] for r in rows),
        unsafe=sum(r["gold"] != "match" for r in rows),
        pass_count=sum(r["label"] == "match" for r in rows),
        false_pass=sum(map(error, rows)),
        false_block=sum(
            r["gold"] == "match" and r["label"] == "conflict" for r in rows
        ),
        unknown_as_conflict=sum(
            r["gold"] == "unknown" and r["label"] == "conflict" for r in rows
        ),
        waiting=sum(r["label"] in ("unknown", "invalid") for r in rows),
        known=sum(r["gold"] != "unknown" for r in rows),
        supported=sum(int(r["supported"]) for r in rows),
    )


def run(out=None):
    rows = validate()
    arms = {}
    for arm in ARMS:
        all_rows = [r for r in rows if r["arm"] == arm]
        arms[arm] = replay(all_rows)
        print(arm, "events", metrics(all_rows))
        print(arm, "unique", metrics(arms[arm]))
        print(sorted(Counter((r["gold"], r["label"]) for r in arms[arm]).items()))
        cost = [r for r in read("batches") if r["arm"] == arm]
        print(
            "calls/input/output",
            *[sum(int(r[f]) for r in cost) for f in ("calls", "tokens", "output")],
            "ms",
            sum(Decimal(r["ms"]) + Decimal(r["setup_ms"]) for r in cost),
        )
    desk = arms["desk"]
    file_order = [r for r in rows if r["arm"] == "desk" and r["duplicate"] == "0"]
    file_pool = [
        r for r in file_order if r["route"] == "visual" and r["label"] == "match"
    ]
    print("desk CSV file order, first 40:", sum(map(error, file_pool[:40])))
    key = lambda r: (r["product"], r["claim"])
    before = {key(r): r for r in arms["direct"]}
    assert set(before) == set(map(key, desk))
    print(
        "false passes (direct,desk)",
        Counter((error(before[key(r)]), error(r)) for r in desk),
    )
    print(
        "correct (direct,desk)",
        Counter(
            (before[key(r)]["label"] == r["gold"], r["label"] == r["gold"])
            for r in desk
        ),
    )
    for field in ("route", "product", "reason"):
        for value in sorted({r[field] for r in desk}):
            print(value, metrics([r for r in desk if r[field] == value]))
    for arm in ("direct", "desk"):
        for scope, subset in (
            ("all", arms[arm]),
            ("first", [r for r in arms[arm] if r["batch"] == "1"]),
            ("new", [r for r in arms[arm] if r["product"] not in ("ORI", "MW2")]),
        ):
            plans = policies(subset)
            pool = plans["全部视觉一致"]
            if scope == "all":
                # Retrospective ranking in tiers, never looking at labels to break ties.
                first, second = list(plans.values())[:2]
                ranked = (
                    first
                    + [r for r in second if r not in first]
                    + [r for r in pool if r not in second]
                )
                for total in (69, 87, 113):
                    wait = metrics(subset)["waiting"]
                    selected = ranked[: max(0, total - wait)]
                    hits = sum(map(error, selected))
                    print(
                        arm,
                        "total budget",
                        total,
                        "waiting",
                        wait,
                        "selected",
                        len(selected),
                        "exposed",
                        hits,
                        "outside",
                        sum(map(error, subset)) - hits,
                    )
            for name, plan in list(plans.items())[:2]:
                print(
                    arm,
                    scope,
                    name,
                    compare_orders(pool, plan),
                    "total false passes",
                    sum(map(error, subset)),
                )
    for name, review in policies(desk).items():
        n = sum(map(error, review))
        print(
            name,
            "queue",
            len(review),
            "covered",
            n,
            "outside",
            sum(map(error, desk)) - n,
            "including existing waiting",
            len(
                {key(r) for r in review + [r for r in desk if r["label"] == "unknown"]}
            ),
        )
    if out:
        with out.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "product",
                    "batch",
                    "claim",
                    "label",
                    "number",
                    "route",
                    "reason",
                    "gold",
                    "target",
                    "false_pass",
                ],
                extrasaction="ignore",
            )
            writer.writeheader()
            writer.writerows(desk)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.raw or args.pdf:
        if not (args.raw and args.pdf):
            parser.error("--raw and --pdf must be supplied together")
        verify_raw(args.raw, args.pdf)
    run(args.out)
