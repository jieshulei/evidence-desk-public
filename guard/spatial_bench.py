"""Second-pass layout trial, scored separately. Scope explicit identifiers only."""

from pathlib import Path
import re, json, sys
from guard import spatial, manuals as kb
from guard.ground_bench import HERE, once
from guard.line_select import select


def scope(doc, query):
    ids = set(
        re.findall(
            r"(?<![a-zA-Z0-9-])[A-Za-z](?=[a-zA-Z0-9-]*\d)[A-Za-z0-9-]{2,}(?![a-zA-Z0-9-])",
            query.upper(),
        )
    )
    owners = {
        r["anchors"][0]["text"].upper() for r in doc["rows"] if len(r["anchors"]) >= 2
    }
    targets = ids & owners
    if len(targets) != 1:
        return doc
    chosen = [
        r
        for r in doc["rows"]
        if r["anchors"] and r["anchors"][0]["text"].upper() in targets
    ]
    return dict(doc, rows=chosen)


def audit(doc, q):
    subset = scope(doc, q)
    result = select(subset, q)
    if result["line"]:
        r = subset["rows"][result["line"] - 1]
        if r["text"] != result["source"]:
            raise ValueError("line mismatch")
        result["line"] = r["id"]
    return result


def run(folder, prefix, out):
    out.mkdir(parents=True, exist_ok=True)
    meta = next(
        [m["name"], m["digest"]]
        for m in kb.api("tags")["models"]
        if m["name"] == kb.MODEL
    )
    if once(out / "model.json", lambda: meta) != meta:
        raise ValueError("model mismatch")
    config = json.loads((HERE / (prefix + "_sources.json")).read_text("utf8"))
    docs = {}
    for k, s in config.items():
        d = spatial.parse(folder / (k + ".pdf"), s["model"])
        if d["sha256"] != s["sha256"]:
            raise ValueError(k)
        if once(out / (k + ".json"), lambda: d) != d:
            raise ValueError("stale layout")
        docs[k] = d
    for i, q in enumerate(
        (HERE / (prefix + "_queries.tsv")).read_text("utf8").splitlines(), 1
    ):
        k, claim = q.split("\t")
        a = once(out / f"{i}-v2.json", lambda: dict(query=q, **audit(docs[k], claim)))
        if a["query"] != q:
            raise ValueError(q)
        print(i, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
