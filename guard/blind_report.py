"""Score runs separately from inference. The gold key never reaches the model."""

import csv, json, statistics, sys
from pathlib import Path
from collections import Counter
from guard import grounded as g
from guard.ground_bench import HERE


def read(p):
    return json.loads(p.read_text("utf8"))


def summary(rows, method):
    positive = [r for r in rows if r["gold"] != "unknown"]
    hard = lambda r: r[method] in ("match", "conflict")
    return dict(
        total=len(rows),
        right=sum(r[method] == r["gold"] for r in rows),
        false_pass=sum(r["gold"] != "match" and r[method] == "match" for r in rows),
        false_alarm=sum(
            r["gold"] != "conflict" and r[method] == "conflict" for r in rows
        ),
        resolved=sum(hard(r) for r in positive),
        correct_known=sum(r[method] == r["gold"] for r in positive),
        manual=sum(not hard(r) for r in rows),
        invalid=sum(r[method] == "invalid" for r in rows),
    )


def score(folder, out):
    queries = (HERE / "blind_queries.tsv").read_text("utf8").splitlines()
    keys = (HERE / "blind_keys.tsv").read_text("utf8").splitlines()
    sources = read(HERE / "blind_sources.json")
    products = {}
    for key, s in sources.items():
        doc = g.kb.extract(folder / (key + ".pdf"), s["model"])
        if doc["sha256"] != s["sha256"]:
            raise ValueError(key)
        idx = read(out / (key + ".json"))
        if idx["generator"] != read(out / "model.json")["name"]:
            raise ValueError(key)
        verified = g.verified_lines(doc, idx)
        products[key] = dict(**s, lines=g.lines(doc), selected=verified, index=idx)
    rows = []
    for i, (q, answer) in enumerate(zip(queries, keys, strict=True), 1):
        key, claim = q.split("\t")
        gold, anchor = answer.split("\t")
        p = products[key]
        ref = (
            [
                n
                for n, (page, line) in p["lines"].items()
                if page == 2 and anchor in line
            ]
            if gold != "unknown"
            else []
        )
        if gold != "unknown" and not ref:
            raise ValueError((q, anchor))
        row = dict(
            id=i,
            product=key,
            claim=claim,
            gold=gold,
            ref=ref,
            anchor=anchor,
            covered=bool(set(ref) & p["selected"].keys()),
        )
        for arm in ("full", "index"):
            a = read(out / f"{i}-{arm}.json")
            if a["query"] != q:
                raise ValueError(q)
            row[arm] = a["label"]
            row[arm + "_line"] = a["line"]
            row[arm + "_basis"] = a["basis"]
            row[arm + "_valid"] = a["valid"]
            row[arm + "_hit"] = a["line"] in ref and a["valid"]
            row[arm + "_tokens"] = a["call"]["tokens"]
            row[arm + "_ms"] = a["call"]["ms"]
            if arm == "index":
                row["checked"] = g.linked(a, p["index"])
            else:
                row["quoted"] = (
                    a["label"] if a["valid"] and a["label"] != "invalid" else "unknown"
                )
        row["fallback"] = (
            row["checked"] if row["checked"] != "unknown" else row["quoted"]
        )
        sel = read(out / f"{i}-select.json")
        if sel["query"] != q or (
            sel["line"] and p["lines"][sel["line"]] != (sel["page"], sel["source"])
        ):
            raise ValueError(q)
        row.update(
            select=sel["label"],
            select_hit=sel["line"] in ref,
            select_line=sel["line"],
            select_ms=sel["call"]["ms"],
            select_tokens=sel["call"]["tokens"],
        )
        rows.append(row)
    return dict(
        model=read(out / "model.json"),
        products=products,
        rows=rows,
        scores={
            k: summary(rows, k)
            for k in ("full", "quoted", "index", "checked", "fallback", "select")
        },
    )


def stats(run):
    rows = run["rows"]
    print(run["model"], run["scores"])
    for k, p in run["products"].items():
        ix = p["index"]
        print(
            k,
            len(ix["accepted"]),
            len(ix["rejected"]),
            Counter(r["reason"] for r in ix["rejected"]),
            sum(r["covered"] for r in rows if r["product"] == k),
        )
    calls = [c for p in run["products"].values() for c in p["index"]["calls"]]
    print(
        "extraction",
        len(calls),
        sum(c["tokens"] for c in calls),
        sum(c["ms"] for c in calls),
    )
    for arm in ["full", "index", "select"]:
        print(
            arm,
            sum(r[arm + "_tokens"] for r in rows),
            statistics.median(r[arm + "_ms"] for r in rows),
            sum(r[arm + "_hit"] for r in rows),
        )
    print(
        "fallback extra",
        sum(r["full_tokens"] for r in rows if r["checked"] == "unknown"),
    )
    print(
        "index only missing",
        [
            (r["id"], r["product"])
            for r in rows
            if r["gold"] != "unknown" and not r["covered"]
        ],
    )


def report(folder, dirs):
    runs = [score(folder, d) for d in dirs]
    for run in runs:
        stats(run)
    data = [dict(model=x["model"]["name"], **r) for x in runs for r in x["rows"]]
    fields = [k for k in data[0] if k not in ("full_basis", "index_basis", "anchor")]
    with (dirs[-1] / "blind.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=fields, extrasaction="ignore", lineterminator="\n"
        )
        w.writeheader()
        w.writerows(data)
    for x in runs:
        for p in x["products"].values():
            p["index"].pop("calls")
    html = (HERE / "blind_report.html").read_text("utf8")
    (dirs[-1] / "review.html").write_text(
        html.replace(
            "/*DATA*/null", json.dumps(runs, ensure_ascii=False).replace("<", r"\u003c")
        ),
        encoding="utf8",
    )


if __name__ == "__main__":
    report(Path(sys.argv[1]), list(map(Path, sys.argv[2:])))
