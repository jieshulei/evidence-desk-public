"""Run paired single-document and top-two tests against the same local model."""

from pathlib import Path
import csv, json, sys, random, time
from guard import manuals as kb

HERE = Path(__file__).parent


def dataset(folder, name):
    sources = json.loads((HERE / f"{name}.json").read_text(encoding="utf8"))
    with (HERE / f"{name}.tsv").open(encoding="utf8") as f:
        cases = list(csv.DictReader(f, delimiter="\t"))
    docs = {}
    for key, item in sources.items():
        path = folder / (key + ".pdf")
        doc = kb.extract(path, item["model"])
        if item["sha256"] != doc["sha256"]:
            raise ValueError(key)
        docs[key] = doc
    for c in cases:
        if c["gold"] != "unknown" and not any(
            r["page"] == int(c["page"]) and c["anchor"] in r["text"]
            for r in docs[c["source"]]["rows"]
        ):
            raise ValueError(c)
    return sources, cases, docs


def run(folder, name, out):
    sources, cases, docs = dataset(folder, name)
    out.mkdir(parents=True, exist_ok=True)
    digest = next(
        m["digest"] for m in kb.api("tags")["models"] if m["name"] == kb.MODEL
    )
    print(kb.MODEL, digest, flush=True)
    for key, d in docs.items():
        docs[key] = kb.build(
            folder / (key + ".pdf"),
            d["model"],
            sources[key]["url"],
            out / "index",
            d["sha256"],
        )
    kb.judge("warmup", "warmup", next(iter(docs.values()))["rows"][:1])
    random.Random(42).shuffle(cases)
    with (out / "answers.jsonl").open("x", encoding="utf8") as f:
        for i, c in enumerate(cases):
            k = c["source"]
            d = docs[k]
            for arm in ["full", "top2"] if i % 2 == 0 else ["top2", "full"]:
                start = time.perf_counter()
                rows = d["rows"] if arm == "full" else kb.search(docs, c["claim"], k)
                ans = kb.judge(d["model"], c["claim"], rows)
                ms = round(1000 * (time.perf_counter() - start))
                result = dict(
                    **c,
                    **ans,
                    arm=arm,
                    ms=ms,
                    model=kb.MODEL,
                    digest=digest,
                    selected=[r["id"] for r in rows],
                    covered=any(
                        r["page"] == int(c["page"]) and c["anchor"] in r["text"]
                        for r in rows
                    ),
                )
                print(json.dumps(result, ensure_ascii=False), file=f, flush=True)
                print(i, arm, ans["label"], ms, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
