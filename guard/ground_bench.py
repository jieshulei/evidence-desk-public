"""Run inference without opening the reference answer file."""

from pathlib import Path
import json, random, sys
from guard import grounded as g

HERE = Path(__file__).parent


def once(path, fn):
    if path.exists():
        return json.loads(path.read_text("utf8"))
    value = fn()
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    return value


def run(folder, out):
    out.mkdir(parents=True, exist_ok=True)
    sources = json.loads((HERE / "blind_sources.json").read_text("utf8"))
    model = next(m for m in g.kb.api("tags")["models"] if m["name"] == g.kb.MODEL)
    identity = dict(name=model["name"], digest=model["digest"])
    if once(out / "model.json", lambda: identity) != identity:
        raise ValueError("model changed")
    docs = {}
    for key, src in sources.items():
        doc = g.kb.extract(folder / (key + ".pdf"), src["model"])
        if doc["sha256"] != src["sha256"]:
            raise ValueError(key)
        idx = once(out / (key + ".json"), lambda: g.build(doc))
        docs[key] = doc, idx, g.verified_lines(doc, idx)
        print(key, len(idx["accepted"]), len(idx["rejected"]), flush=True)
    if "--index" in sys.argv:
        return
    questions = (HERE / "blind_queries.tsv").read_text("utf8").strip().splitlines()
    order = list(enumerate(questions, 1))
    random.Random(42).shuffle(order)
    for j, (i, q) in enumerate(order):
        key, claim = q.split("\t")
        doc, idx, selected = docs[key]
        for arm in ["full", "index"] if j % 2 == 0 else ["index", "full"]:
            records = g.lines(doc) if arm == "full" else selected
            ans = once(
                out / f"{i}-{arm}.json",
                lambda: dict(query=q, **g.judge(doc["model"], claim, records)),
            )
            if ans["query"] != q:
                raise ValueError("question changed")
        print(j + 1, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
