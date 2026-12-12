"""Run a ten-batch stream. Input files contain only queries, never reference answers."""

from pathlib import Path
import json, sys, time, hashlib
from guard import reuse as rv
from guard.ground_bench import HERE
import pynvml as nv

ARMS = ["direct", "open", "desk"]


def read(p):
    return json.loads(p.read_text("utf8"))


def put(p, obj):
    with p.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False)


def run(folder, out):
    out.mkdir(parents=True, exist_ok=True)
    src = read(HERE / "reuse_sources.json")
    jobs = read(HERE / "reuse_queries.json")
    model = next(m for m in rv.kb.api("tags")["models"] if m["name"] == rv.kb.MODEL)
    if "vision" not in rv.kb.api("show", model=rv.kb.MODEL)["capabilities"]:
        raise ValueError("vision model required")
    nv.nvmlInit()
    gpu = nv.nvmlDeviceGetHandleByIndex(0)

    def measure(fn):
        energy = lambda: nv.nvmlDeviceGetTotalEnergyConsumption(gpu)
        e = energy()
        start = time.perf_counter()
        r = fn()
        elapsed = 1000 * (time.perf_counter() - start)
        return r, dict(ms=round(elapsed, 2), joules=(energy() - e) / 1000)

    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    meta = dict(
        name=model["name"],
        digest=model["digest"],
        gpu=nv.nvmlDeviceGetName(gpu),
        ctx=rv.CTX,
        inputs={
            p: digest(HERE / p)
            for p in (
                "reuse.py",
                "reuse_bench.py",
                "reuse_sources.json",
                "reuse_queries.json",
                "matrix.py",
                "scope_mask.py",
                "scoped.py",
            )
        },
    )
    if (out / "run.json").exists():
        if meta != read(out / "run.json"):
            raise ValueError("changed run")
    else:
        put(out / "run.json", meta)
    for j, (k, s) in enumerate(src.items()):
        path = folder / (k + ".pdf")
        if digest(path) != s["sha256"]:
            raise ValueError(k)
        for arm in ARMS[j % 3 :] + ARMS[: j % 3]:
            target = out / f"{k}-{arm}.json"
            if target.exists():
                continue
            # Same unrelated prefix before each stream, then let prompt caches work.
            rv.kb.api(
                "chat",
                model=rv.kb.MODEL,
                stream=False,
                think=False,
                options=dict(num_ctx=rv.CTX, num_predict=4, temperature=0),
                messages=[dict(role="user", content="Return 1.")],
            )
            reviewer, build = measure(lambda: rv.Batch(path, s["model"], arm))
            stream = []
            for i, qs in enumerate(jobs[k], 1):
                result, cost = measure(lambda: reviewer.review(qs))
                stream.append(dict(**result, **cost))
                print(
                    k,
                    arm,
                    i,
                    cost["ms"],
                    len(result["calls"]),
                    sum(c["tokens"] for c in result["calls"]),
                    sum(a["label"] == "invalid" for a in result["answers"]),
                    flush=True,
                )
            put(target, dict(build=build, batches=stream))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
