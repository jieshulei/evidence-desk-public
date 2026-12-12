"""Use the second-pass parser on an arbitrary trusted local PDF, preserving provenance."""

import json
from argparse import ArgumentParser
from pathlib import Path
from guard.spatial import parse
from guard.spatial_bench import audit
from guard import manuals as kb


def review(doc, claim):
    answer = audit(doc, claim)
    n = answer["line"]
    e = doc["rows"][n - 1] if n else None
    if e and (e["text"] != answer["source"] or e["page"] != answer["page"]):
        raise ValueError("source mismatch")
    return dict(
        query=claim,
        model=kb.MODEL,
        suggestion=answer["label"],
        review_required=True,
        evidence=e,
        notes="标题和参数归属为几何推断，请核对原始页。",
    )


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("file", type=Path)
    p.add_argument("product")
    p.add_argument("claims", nargs="+")
    args = p.parse_args()
    d = parse(args.file, args.product)
    print(
        json.dumps(
            dict(
                sha256=d["sha256"],
                product=d["model"],
                page_sizes=d["pages"],
                results=[review(d, q) for q in args.claims],
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
