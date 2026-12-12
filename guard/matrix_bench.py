"""Run post-hoc matrix regression on specified products, without answer access."""

from pathlib import Path
import json, sys
from guard.matrix import parse, review
from guard.ground_bench import HERE, once
from guard.manuals import api, MODEL


def run(folder, out, keys):
    out.mkdir(parents=True, exist_ok=True)
    meta = next(m for m in api("tags")["models"] if m["name"] == MODEL)
    identity = dict(name=MODEL, digest=meta["digest"])
    if once(out / "model.json", lambda: identity) != identity:
        raise ValueError("model mismatch")
    sources = json.loads((HERE / "transfer7_sources.json").read_text("utf8"))
    docs = {k: parse(folder / (k + ".pdf")) for k in keys}
    for k, d in docs.items():
        if (
            d["sha256"] != sources[k]["sha256"]
            or once(out / (k + ".json"), lambda: d) != d
        ):
            raise ValueError(k)
    for i, q in enumerate(
        (HERE / "transfer7_queries.tsv").read_text("utf8").splitlines(), 1
    ):
        k, claim = q.split("\t")
        if k in docs:
            r = once(
                out / f"{i}.json", lambda: review(docs[k], sources[k]["model"], claim)
            )
            if r["claim"] != claim or (r["row"] and r["row"] not in docs[k]["rows"]):
                raise ValueError(q)
            print(i, r["checked"], (r["row"] or {}).get("text", "-"), flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
