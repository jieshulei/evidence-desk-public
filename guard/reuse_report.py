"""Score independently locked labels and generate per-batch compute telemetry."""

from decimal import Decimal
from pathlib import Path
import csv, hashlib, json, sys
from guard.ground_bench import HERE

ARMS = ("direct", "open", "desk")


def read(p):
    return json.loads(p.read_text("utf8"))


def collect(root, partial=False):
    meta = read(root / "run.json")
    for f, d in meta["inputs"].items():
        if hashlib.sha256((HERE / f).read_bytes()).hexdigest() != d:
            raise ValueError("benchmark drift " + f)
    inputs = read(HERE / "reuse_queries.json")
    keys = read(HERE / "reuse_keys.json")
    data = []
    batches = []
    for k, jobs in inputs.items():
        for arm in ARMS:
            path = root / f"{k}-{arm}.json"
            if not path.exists() and partial:
                continue
            run = read(path)
            seen = set()
            for n, (qs, answers, result) in enumerate(
                zip(jobs, keys[k], run["batches"], strict=True), 1
            ):
                points = []
                for q, ref, pred in zip(qs, answers, result["answers"], strict=True):
                    gold = ref["label"]
                    label = pred["label"]
                    correct = label == gold
                    known = gold != "unknown"
                    number = (
                        known
                        and bool(pred["number"])
                        and Decimal(pred["number"]) == Decimal(ref["number"])
                    )
                    points.append(
                        dict(
                            product=k,
                            arm=arm,
                            batch=n,
                            field=ref["field"],
                            claim=q,
                            gold=gold,
                            label=label,
                            target=ref["number"],
                            number=pred["number"],
                            route=pred["route"],
                            duplicate=int(q in seen),
                            correct=int(correct),
                            supported=int(number and correct),
                            false_pass=int(label == "match" and not correct),
                            review=int(label in ("unknown", "invalid")),
                            invalid=int(label == "invalid"),
                        )
                    )
                    seen.add(q)
                data.extend(points)
                if sum(r["duplicate"] for r in points) != result["exact"] and not any(
                    r["invalid"] for r in data
                ):
                    raise ValueError("memo")
                calls = result["calls"]
                batches.append(
                    dict(
                        product=k,
                        arm=arm,
                        batch=n,
                        n=len(points),
                        setup_ms=run["build"]["ms"] if n == 1 else 0,
                        ms=result["ms"],
                        joules=result["joules"]
                        + (run["build"]["joules"] if n == 1 else 0),
                        calls=len(calls),
                        images=sum(c["images"] for c in calls),
                        tokens=sum(c["tokens"] for c in calls),
                        output=sum(c["output"] for c in calls),
                        exact=result["exact"],
                        fields=result["field_reuse"],
                        scalar=sum(
                            r["route"] == "scalar" and not r["duplicate"]
                            for r in points
                        ),
                        **{
                            f: sum(r[f] for r in points)
                            for f in (
                                "correct",
                                "supported",
                                "review",
                                "false_pass",
                                "invalid",
                            )
                        },
                    )
                )
    return data, batches


def stats(rows):
    for k in ["ALL", "NEW", "OLD", *dict.fromkeys(r["product"] for r in rows)]:
        for period in ("first", "later", "total"):
            for arm in ARMS:
                sel = [
                    r
                    for r in rows
                    if r["arm"] == arm
                    and (period == "total" or (r["batch"] == 1) == (period == "first"))
                    and (
                        k == "ALL"
                        or k == r["product"]
                        or k in ("NEW", "OLD")
                        and (r["product"] in ("MW2", "ORI")) == (k == "OLD")
                    )
                ]
                if not sel:
                    continue
                total = lambda f: sum(r[f] for r in sel)
                yield dict(
                    product=k,
                    period=period,
                    arm=arm,
                    seconds=round((total("ms") + total("setup_ms")) / 1000, 3),
                    gpu_Wh=round(total("joules") / 3600, 4),
                    **{
                        f: total(f)
                        for f in (
                            "n",
                            "correct",
                            "false_pass",
                            "review",
                            "invalid",
                            "supported",
                            "calls",
                            "images",
                            "tokens",
                            "output",
                            "exact",
                            "fields",
                            "scalar",
                        )
                    },
                )


def write(path, rows):
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    data, batches = collect(root, "--partial" in sys.argv)
    summary = list(stats(batches))
    if "--partial" not in sys.argv:
        payload = json.dumps(
            dict(rows=data, batches=batches, sources=read(HERE / "reuse_sources.json")),
            ensure_ascii=False,
        ).replace("<", r"\u003c")
        (root / "review.html").write_text(
            (HERE / "reuse_report.html")
            .read_text("utf8")
            .replace("/*DATA*/null", payload),
            "utf8",
        )
        for name, rows in [
            ("results", data),
            ("batches", batches),
            ("summary", summary),
        ]:
            write(root / f"reuse-{name}.csv", rows)
    for r in summary:
        if r["period"] == "total" or r["product"] == "ALL":
            print(*r.values())
