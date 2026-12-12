"""Matched document comparison. Never reads scoring keys."""

from pathlib import Path
import argparse, json, random
from guard import ownership, layout, manuals as kb
from guard.line_select import select
from guard.ground_bench import once, HERE


def inputs(folder, prefix):
    sources = json.loads((HERE / (prefix + "_sources.json")).read_text("utf8"))
    docs = {}
    for key, s in sources.items():
        path = folder / (key + ".pdf")
        flat = kb.extract(path, s["model"])
        tagged = layout.parse(path, s["model"])
        if flat["sha256"] != s["sha256"] or tagged["sha256"] != s["sha256"]:
            raise ValueError("document fingerprint mismatch " + key)
        plain = dict(
            tagged, rows=[dict(r, text=r["box"]["text"]) for r in tagged["rows"]]
        )
        docs[key] = dict(flat=flat, layout=tagged, plain=plain)
    return docs


def run(folder, prefix, out, arms):
    docs = inputs(folder, prefix)
    out.mkdir(parents=True, exist_ok=True)
    tags = kb.api("tags")["models"]
    identity = next((m["name"], m["digest"]) for m in tags if m["name"] == kb.MODEL)
    if tuple(once(out / "model.json", lambda: identity)) != identity:
        raise ValueError("wrong model")
    for key, d in docs.items():
        if once(out / (key + ".json"), lambda: d["layout"]) != d["layout"]:
            raise ValueError("layout changed")
    questions = (
        (HERE / (prefix + "_queries.tsv")).read_text("utf8").strip().splitlines()
    )
    work = list(enumerate(questions, 1))
    random.Random(42).shuffle(work)
    for j, (i, q) in enumerate(work):
        key, claim = q.split("\t")
        for arm in arms[j % len(arms) :] + arms[: j % len(arms)]:
            result = once(
                out / f"{i}-{arm}.json",
                lambda: dict(
                    query=q,
                    **(
                        ownership.review(docs[key]["layout"], claim)
                        if arm == "masked"
                        else select(docs[key][arm], claim)
                    ),
                ),
            )
            if result["query"] != q:
                raise ValueError("question changed")
        print(j + 1, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("prefix")
    p.add_argument("out", type=Path)
    p.add_argument("arms", nargs="+", choices=["flat", "plain", "layout", "masked"])
    args = p.parse_args()
    run(**vars(args))
