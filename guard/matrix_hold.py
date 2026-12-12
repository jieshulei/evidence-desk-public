"""Last additional brand. Use the frozen matrix parser and the same full text prompt."""

from guard import matrix, scope_bench as bench
from pathlib import Path
import json, sys
from guard.ground_bench import HERE, once


def run(path, out, tracks=False):
    out.mkdir(exist_ok=True, parents=True)
    src = json.loads((HERE / "matrix_hold.json").read_text("utf8"))
    model = src["model"]
    doc = matrix.parse(path, infer_tracks=tracks)
    flat = bench.prepare(path)
    if doc["sha256"] != src["sha256"] or flat["sha256"] != src["sha256"]:
        raise ValueError(path)
    meta = next(
        m for m in bench.g.kb.api("tags")["models"] if m["name"] == bench.g.kb.MODEL
    )
    identity = dict(name=meta["name"], digest=meta["digest"])
    if once(out / "model.json", lambda: identity) != identity:
        raise ValueError("model mismatch")
    for i, q in enumerate((HERE / "matrix_hold.tsv").read_text("utf8").splitlines(), 1):
        a = once(out / f"{i}-flat.json", lambda: bench.review(flat["flat"], model, q))
        b = once(
            out / f"{i}-matrix.json",
            lambda: matrix.review(doc, model, q, infer_tracks=tracks),
        )
        if a["claim"] != q or b["claim"] != q:
            raise ValueError(i)
        print(i, a["label"], b["checked"], b["reason"], flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), "--tracks" in sys.argv)
