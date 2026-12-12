"""Score locked labels and evidence separately. Local output embeds private page previews."""

import base64, csv, json, re, subprocess, sys
from pathlib import Path
from guard.layout_bench import HERE, inputs
from guard.spatial import parse
from guard.grounded import lines


def read(p):
    return json.loads(p.read_text("utf8"))


def norm(s):
    return re.sub(r"\s+", "", s).casefold()


def contains(s, key):
    if key == "-":
        return True
    return all(norm(t) in norm(s) for t in key.split("&"))


def proof(entry, page, value, field, owner):
    if not page or entry["page"] != page:
        return False
    s = entry["text"]
    text = entry.get("box", {}).get("text", s)
    if not re.search(r"(?<![\d.])" + re.escape(norm(value)) + r"(?!\d)", norm(text)):
        return False
    if re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+", owner) and not re.search(
        r"(?<![\w-])" + re.escape(owner) + r"(?![\w-])", s, re.I
    ):
        return False
    return contains(s, field) and contains(s, owner)


def cases(group):
    path = HERE / ("regression_keys.tsv" if group == "blind" else group + "_keys.tsv")
    specs = path.read_text("utf8").splitlines()
    qs = (HERE / (group + "_queries.tsv")).read_text("utf8").splitlines()
    if group == "blind":
        old = (HERE / "blind_keys.tsv").read_text("utf8").splitlines()
        assert [r.split("\t")[0] for r in old] == [r.split("\t")[0] for r in specs]
    for i, (q, s) in enumerate(zip(qs, specs, strict=True), 1):
        key, claim = q.split("\t")
        gold, p, v, f, o = s.split("\t")
        yield dict(
            id=i,
            product=key,
            claim=claim,
            gold=gold,
            page=int(p),
            value=v,
            field=f,
            owner=o,
        )


def answer(root, group, size, i, arm):
    if arm == "flat" and group == "blind":
        base = root / ("blind" + size)
        meta = read(base / "model.json")
        if [meta["name"], meta["digest"]] != read(
            root / ("layout" + size) / "model.json"
        ):
            raise ValueError("model")
        path = base / f"{i}-select.json"
    else:
        base = root / (
            "v2-" + group
            if arm == "v2"
            else ("layout" if group == "blind" else group) + size
        )
        path = base / f"{i}-{arm}.json"
    return read(path)


def score(folder, root, group, size, arms):
    docs = inputs(folder, group)
    if "v2" in arms:
        for key, d in docs.items():
            d["v2"] = parse(folder / (key + ".pdf"), d["layout"]["model"])
    results = []
    for c in cases(group):
        key = c["product"]
        d = docs[key]
        ref = c["page"], c["value"], c["field"], c["owner"]
        for arm in arms:
            a = answer(root, group, size, c["id"], arm)
            if a["query"] != key + "\t" + c["claim"]:
                raise ValueError(a["query"])
            doc = d["layout" if arm == "masked" else arm]
            if arm == "flat":
                entries = [dict(text=t, page=p) for p, t in lines(doc).values()]
            else:
                entries = doc["rows"]
            n = a["line"]
            selected = entries[n - 1] if n else None
            if selected and (
                selected["text"] != a["source"] or selected["page"] != a["page"]
            ):
                raise ValueError("stale result")
            hit = bool(selected and proof(selected, *ref))
            # Multi-column flat rows may contain the right number in a different column.
            results.append(
                dict(
                    group=group,
                    model=size,
                    arm=arm,
                    **c,
                    label=a["label"],
                    line=n,
                    correct=a["label"] == c["gold"],
                    available=any(proof(e, *ref) for e in entries),
                    hit=hit,
                    grounded=hit and a["label"] == c["gold"],
                    source=a["source"],
                    selected_page=a["page"],
                    reason=a.get("reason", ""),
                    boxes=(
                        [*selected["anchors"], selected["box"]]
                        if n and arm != "flat"
                        else []
                    ),
                )
            )
    return results, docs


def stats(rows):
    return [
        sum(r["correct"] for r in rows),
        sum(r["available"] for r in rows),
        sum(r["hit"] for r in rows),
        sum(r["grounded"] for r in rows),
        sum(r["gold"] != "match" and r["label"] == "match" for r in rows),
        sum(r["label"] in ("unknown", "invalid") for r in rows),
    ]


def render(path, page, out):
    dest = out / (path.stem + "-" + str(page))
    subprocess.run(
        [
            "pdftoppm",
            "-jpeg",
            "-jpegopt",
            "quality=84",
            "-scale-to",
            "1450",
            "-f",
            str(page),
            "-l",
            str(page),
            "-singlefile",
            str(path),
            str(dest),
        ],
        check=True,
        capture_output=True,
    )
    return (
        "data:image/jpeg;base64,"
        + base64.b64encode(dest.with_suffix(".jpg").read_bytes()).decode()
    )


def export(folder, root):
    out = root / "layout-report"
    out.mkdir(parents=True, exist_ok=True)
    products = {}
    rows = []
    for group in ["blind", "novel", "fresh"]:
        config = read(HERE / (group + "_sources.json"))
        for size in ["4"] if group == "fresh" else ["4", "8"]:
            arms = ["flat", "plain", "layout", "masked"] + (
                ["v2"] if size == "4" else []
            )
            results, docs = score(folder, root, group, size, arms)
            rows += results
            for arm in arms:
                print(group, size, arm, stats([r for r in results if r["arm"] == arm]))
            for key, doc in docs.items():
                products[key] = dict(
                    **config[key], sizes=doc["layout"]["pages"], images={}
                )
    with (out / "results.csv").open("w", encoding="utf8", newline="") as f:
        fields = [k for k in rows[0] if k not in ("source", "boxes")]
        writer = csv.DictWriter(f, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for r in rows:
        product = products[r["product"]]
        for page in (r["page"], r["selected_page"]):
            if page and page not in product["images"]:
                product["images"][page] = render(
                    folder / (r["product"] + ".pdf"), page, out
                )
    snapshot = HERE.parent / "docs" / "layout-results.csv"
    same_run = snapshot.exists() and snapshot.read_text("utf8") == (
        out / "results.csv"
    ).read_text("utf8")
    notes = {}
    for t in (HERE / "fresh_review.tsv").read_text("utf8").splitlines():
        i, ok, desc = t.split("\t")
        notes[int(i)] = f"事后核对 · 单元格选{ok}。{desc}"
    for r in rows:
        if same_run and r["group"] == "fresh" and r["arm"] == "v2":
            r["note"] = notes.get(r["id"], "")
    template = (HERE / "layout_report.html").read_text("utf8")
    data = json.dumps(dict(rows=rows, products=products), ensure_ascii=False).replace(
        "<", r"\u003c"
    )
    (out / "review.html").write_text(
        template.replace("/*DATA*/null", data), encoding="utf8"
    )


if __name__ == "__main__":
    export(Path(sys.argv[1]), Path(sys.argv[2]))
