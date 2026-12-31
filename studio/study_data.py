"""Build the public experiment subset from scored rows. No PDF text or private logs."""

from pathlib import Path
import csv, json, sys

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from guard.triage import replay, policies, compare_orders

read = lambda name: list(
    csv.DictReader((root / f"docs/reuse-{name}.csv").open(encoding="utf8"))
)
sources = json.loads((root / "guard/reuse_sources.json").read_text("utf8"))
rows = read("results")
arms = ["direct", "open", "desk"]
examples = []
for key, field, first in [("ORI", 1, 1), ("OMR2", 5, 1), ("ORI", 4, 1), ("MW2", 8, 5)]:
    selected = [
        r
        for r in rows
        if r["product"] == key and r["field"] == str(field) and int(r["batch"]) == first
    ]
    assert [r["arm"] for r in selected] == arms
    r = selected[0]
    src = sources[key]
    examples.append(
        dict(
            claim=r["claim"],
            gold=r["gold"],
            number=r["target"],
            link=src["url"] + "#page=" + str(src.get("offset", 0) + 1),
            results=[dict(label=x["label"], value=x["number"]) for x in selected],
        )
    )


def paired(group, stop):
    # Pair on the exact document and claim, retaining the first occurrence per arm.
    seen = {}
    for row in sorted(rows, key=lambda r: int(r["batch"])):
        if int(row["batch"]) > stop or (
            group != "ALL" and (row["product"] in ("MW2", "ORI")) != (group == "OLD")
        ):
            continue
        entry = seen.setdefault((row["product"], row["claim"]), {})
        assert (row["arm"] in entry) == (row["duplicate"] == "1")
        entry.setdefault(row["arm"], row)
    counts = [0] * 4
    for entry in seen.values():
        assert set(entry) == set(arms) and len({x["gold"] for x in entry.values()}) == 1
        direct, desk = entry["direct"], entry["desk"]
        counts[
            2 * int(direct["label"] == direct["gold"])
            + int(desk["label"] == desk["gold"])
        ] += 1
    neither, gain, loss, both = counts
    desk_rows = replay([entry["desk"] for entry in seen.values()])
    plans = policies(desk_rows)
    pool = plans["全部视觉一致"]
    risks = [compare_orders(pool, plans[k]) for k in ("数值矛盾", "矛盾或多值等", "全部视觉一致")]
    return dict(
        risks=risks,
        waiting=sum(int(r["review"]) for r in desk_rows),
        total=len(seen),
        direct=both + loss,
        desk=both + gain,
        gain=gain,
        loss=loss,
        neither=neither,
    )


pairs = []
stats = []
for key in ["ALL", "NEW", "OLD"]:
    pairs.append([paired(key, stop) for stop in range(1, 11)])
    group = []
    for arm in arms:
        result = []
        batch = [
            b
            for b in read("batches")
            if b["arm"] == arm
            and (key == "ALL" or (b["product"] in ("MW2", "ORI")) == (key == "OLD"))
        ]
        for stop in range(1, 11):
            items = [b for b in batch if int(b["batch"]) <= stop]
            count = lambda field: sum(int(b[field]) for b in items)
            result.append(
                dict(
                    n=count("n"),
                    ok=count("correct"),
                    bad=count("false_pass"),
                    review=count("review"),
                    seconds=round(
                        sum(float(b["ms"]) + float(b["setup_ms"]) for b in items)
                        / 1000,
                        3,
                    ),
                )
            )
        group.append(result)
    stats.append(group)
data = (
    json.dumps(
        dict(examples=examples, stats=stats, pairs=pairs), ensure_ascii=False, indent=2
    )
    + "\n"
)
(root / "studio/study.json").write_text(data, encoding="utf8", newline="\n")
