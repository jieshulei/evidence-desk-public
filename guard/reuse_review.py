"""Run one arm on a trusted PDF and a JSON array of batches of up to ten claims."""

import argparse, json, time
from pathlib import Path
from guard.reuse import Batch, kb
from guard.triage import ReviewQueue


def run(path, title, arm, queries):
    if (
        not isinstance(queries, list)
        or not queries
        or any(
            not isinstance(qs, list)
            or not 1 <= len(qs) <= 10
            or any(not isinstance(q, str) or not q.strip() or "\n" in q for q in qs)
            for qs in queries
        )
    ):
        raise ValueError(
            '输入应为 [["第一条", "第二条"], ["下一批"]]，每批 1 至 10 条单行文案'
        )
    if "vision" not in kb.api("show", model=kb.MODEL)["capabilities"]:
        raise ValueError("select a local vision model")
    t = time.perf_counter()
    reviewer = Batch(path, title, arm)
    out = dict(
        model=kb.MODEL,
        arm=arm,
        title=title,
        sha256=reviewer.sha,
        setup_ms=round((time.perf_counter() - t) * 1000, 2),
        batches=[],
    )
    queue = ReviewQueue()
    for batch in queries:
        start = time.perf_counter()
        r = reviewer.review(batch)
        # Cache entries are shared across batches. Never mutate the model's answer.
        r["answers"] = [
            dict(answer, review_reason=queue.reason(q, answer))
            for q, answer in zip(batch, r["answers"], strict=True)
        ]
        out["batches"].append(
            dict(
                queries=batch,
                elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
                **r
            )
        )
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("title")
    p.add_argument("arm", choices=["direct", "open", "desk"])
    p.add_argument("claims", type=Path)
    args = p.parse_args()
    result = run(
        args.path, args.title, args.arm, json.loads(args.claims.read_text("utf-8-sig"))
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
