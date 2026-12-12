"""Audit locked model outputs, export predictions and a local-only replay."""

import csv, json, re, sys, hashlib, statistics, math
from guard import matrix
from pathlib import Path
from guard.ground_bench import HERE
from guard.layout_report import render
from guard.scope_bench import SYSTEM, prepare
from guard.scope_mask import PROMPT
from guard.scoped import compare
from pypdf import PdfReader

ARMS = ("flat", "scope", "checked", "mask")


def read(p):
    return json.loads(p.read_text("utf8"))


def scoring(prefix, out, folder):
    config = read(HERE / (prefix + "_sources.json"))
    meta = read(out / "model.json")
    if meta["system"] != SYSTEM:
        raise ValueError("prompt changed")
    docs = {}
    for k, src in config.items():
        p = folder / (k + ".pdf")
        doc = read(out / (k + ".json"))
        fresh = prepare(p)
        if fresh["sha256"] != src["sha256"] or any(
            fresh[a] != doc[a] for a in ("sha256", "flat", "scope")
        ):
            raise ValueError("source or parser changed: " + k)
        docs[k] = doc
    queries = (HERE / (prefix + "_queries.tsv")).read_text("utf8").splitlines()
    keys = (HERE / (prefix + "_keys.tsv")).read_text("utf8").splitlines()
    for i, (q, key) in enumerate(zip(queries, keys, strict=True), 1):
        k, claim = q.split("\t")
        gold, page, value = key.split("\t")[:3]
        page = int(page)
        offset = config[k].get("offset", 0)
        for arm in ARMS:
            a = "scope" if arm == "checked" else arm
            r = read(out / f"{i}-{a}.json")
            if (r["key"], r["claim"]) != (k, claim):
                raise ValueError(q)
            if a == "mask" and r["system"] != PROMPT:
                raise ValueError("mask prompt changed")
            if a != "mask" and r["model"] != config[k]["model"]:
                raise ValueError("model title")
            n = r["line"]
            row = docs[k]["flat" if a == "flat" else "scope"][n - 1] if n else None
            if n < 0 or row != r["row"]:
                raise ValueError("evidence changed")
            call = r["call"]
            if call["stop"] == "stop":
                raw = json.loads(call["raw"])
                if raw["evidence"] != n or raw.get("label") != r.get("label"):
                    raise ValueError("raw answer")
            if arm in ("checked", "mask") and (
                arm == "mask" or r["label"] in ("match", "conflict")
            ):
                if compare(claim, row) != (r["checked"], r["reason"]):
                    raise ValueError("comparator drift")
            label = r["checked" if arm in ("checked", "mask") else "label"]
            selected = (row or {}).get("page", 0)
            magnitude = re.search(r"\d+(?:\.\d+)?", value)
            text = (row or {}).get("box", row or {}).get("text", "")
            # A location sanity check only: does not check the owner or field.
            contains = bool(
                page
                and selected == page
                and magnitude
                and re.search(
                    r"(?<![\d.])" + re.escape(magnitude[0]) + r"(?!\d|\.\d)", text
                )
            )
            yield dict(
                group=prefix,
                id=i,
                product=k,
                claim=claim,
                arm=arm,
                gold=gold,
                reference_page=page + offset if page else 0,
                reference_value=value,
                label=label,
                line=n,
                selected_page=selected + offset if selected else 0,
                correct=label == gold,
                false_pass=gold != "match" and label == "match",
                review=label not in ("match", "conflict"),
                page_number_hit=contains,
                tokens=call["tokens"],
                output=call["output"],
                ms=call["ms"],
                stop=call["stop"],
                reason=r.get("reason") if arm in ("checked", "mask") else "",
                row=row,
            )


def summary(rows):
    for group in dict.fromkeys(r["group"] for r in rows):
        group_rows = [r for r in rows if r["group"] == group]
        for product in ["ALL", *dict.fromkeys(r["product"] for r in group_rows)]:
            subset = [
                r for r in group_rows if product == "ALL" or r["product"] == product
            ]
            base = [r["correct"] for r in subset if r["arm"] == "flat"]
            for a in dict.fromkeys(r["arm"] for r in subset):
                arm = [r for r in subset if r["arm"] == a]
                count = lambda k: sum(r[k] for r in arm)
                win = sum(
                    not b and r["correct"] for b, r in zip(base, arm, strict=True)
                )
                loss = sum(
                    b and not r["correct"] for b, r in zip(base, arm, strict=True)
                )
                yield dict(
                    group=group,
                    product=product,
                    arm=a,
                    n=len(arm),
                    correct=count("correct"),
                    false_pass=count("false_pass"),
                    review=count("review"),
                    correct_known=sum(
                        r["correct"] and r["gold"] != "unknown" for r in arm
                    ),
                    correct_page_number=sum(
                        r["correct"] and r["page_number_hit"] for r in arm
                    ),
                    wins=win,
                    losses=loss,
                    tokens=count("tokens"),
                    output=count("output"),
                    median_ms=statistics.median(r["ms"] for r in arm),
                    p95_ms=sorted(r["ms"] for r in arm)[math.ceil(len(arm) * 0.95) - 1],
                )


def write(path, data):
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(
            f,
            [k for k in data[0] if k != "row"],
            extrasaction="ignore",
            lineterminator="\n",
        )
        w.writeheader()
        w.writerows(data)


def followups(folder, root, rows, sources):
    sources["ORI"] = read(HERE / "matrix_hold.json")
    model = read(root / "scope-new8" / "model.json")
    for run in ["matrix-hold8", "matrix-repair8", "matrix8"]:
        if read(root / run / "model.json") != dict(
            name=model["model"], digest=model["digest"]
        ):
            raise ValueError("model drift")
    docs = {}
    for k in ["MW2", "SOL", "ORI"]:
        for tracks in ([False, True] if k == "ORI" else [False]):
            doc = matrix.parse(folder / (k + ".pdf"), infer_tracks=tracks)
            if doc["sha256"] != sources[k]["sha256"]:
                raise ValueError(k)
            docs[k, tracks] = doc

    def update(base, r, arm):
        k = base["product"]
        if r["claim"] != base["claim"]:
            raise ValueError("claim")
        row = r["row"]
        if (
            row
            and arm != "flat"
            and row not in docs[k, k == "ORI" and arm == "repair"]["rows"]
        ):
            raise ValueError("row")
        label = r["label"] if arm == "flat" else r["checked"]
        call = r["call"] or dict(tokens=0, output=0, ms=0, stop="no_candidate")
        number = re.search(r"\d+(?:\.\d+)?", base["reference_value"])
        page = row["page"] + sources[k].get("offset", 0) if row else 0
        text = (row or {}).get("box", row or {}).get("text", "")
        hit = bool(
            page
            and page == base["reference_page"]
            and number
            and re.search(r"(?<![\d.])" + re.escape(number[0]) + r"(?!\d|\.\d)", text)
        )
        return dict(
            base,
            arm=arm,
            label=label,
            line=r.get("line", 0),
            selected_page=page,
            correct=label == base["gold"],
            false_pass=label == "match" and base["gold"] != "match",
            review=label not in ("match", "conflict"),
            page_number_hit=hit,
            tokens=call["tokens"],
            output=call["output"],
            ms=call["ms"],
            stop=call["stop"],
            reason=r.get("reason", ""),
            row=row,
        )

    for r in list(rows):
        if (
            r["group"] == "transfer7"
            and r["arm"] == "flat"
            and r["product"] in ("MW2", "SOL")
        ):
            base = dict(r, group="repair20")
            yield base
            yield update(
                base, read(root / "matrix8" / (str(r["id"]) + ".json")), "repair"
            )
    queries = (HERE / "matrix_hold.tsv").read_text("utf8").splitlines()
    keys = (HERE / "matrix_hold_keys.tsv").read_text("utf8").splitlines()
    for i, (q, key) in enumerate(zip(queries, keys, strict=True), 1):
        gold, value = key.split("\t")
        base = dict(
            group="last",
            product="ORI",
            id=i,
            claim=q,
            gold=gold,
            reference_page=0 if gold == "unknown" else 1,
            reference_value=value,
        )
        for run, a, arm in [
            ("matrix-hold8", "flat", "flat"),
            ("matrix-hold8", "matrix", "first"),
            ("matrix-repair8", "matrix", "repair"),
        ]:
            yield update(base, read(root / run / f"{i}-{a}.json"), arm)


def export(folder, root):
    out = root / "scope-report"
    out.mkdir(exist_ok=True)
    rows = []
    sources = {}
    for group, run in [("transfer7", "scope-new8"), ("fresh", "scope-old8")]:
        if read(root / run / "model.json") != read(root / "scope-new8" / "model.json"):
            raise ValueError("mixed models")
        rows.extend(scoring(group, root / run, folder))
        sources.update(read(HERE / (group + "_sources.json")))
    if (root / "matrix-repair8").exists():
        rows.extend(followups(folder, root, rows, sources))
    stats = list(summary(rows))
    write(out / "scope-results.csv", rows)
    write(out / "scope-summary.csv", stats)
    for s in stats:
        if s["product"] == "ALL":
            print(s, flush=True)
    images = {}
    for r in rows:
        k = r["product"]
        src = sources[k]
        for number in (r["reference_page"], r["selected_page"]):
            key = f"{k}-{number}"
            if not number or key in images:
                continue
            p = folder / (k + ".pdf")
            page = number - src.get("offset", 0)
            box = PdfReader(p).pages[page - 1].mediabox
            images[key] = dict(
                src=render(p, page, out),
                width=float(box.width),
                height=float(box.height),
            )
    payload = json.dumps(
        dict(
            rows=rows,
            stats=stats,
            images=images,
            sources=sources,
            meta=read(root / "scope-new8" / "model.json"),
        ),
        ensure_ascii=False,
    ).replace("<", r"\u003c")
    html = (
        (HERE / "scope_report.html").read_text("utf8").replace("/*DATA*/null", payload)
    )
    (out / "review.html").write_text(html, "utf8")


if __name__ == "__main__":
    export(Path(sys.argv[1]), Path(sys.argv[2]))
