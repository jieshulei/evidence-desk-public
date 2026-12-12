"""Read a local manual and show the original text behind a model-selected line."""

import argparse
from pathlib import Path
import json
from guard import grounded as g
from guard.line_select import select


def inspect(doc, claim):
    answer = select(doc, claim)
    records = g.lines(doc)
    n = answer["line"]
    # Neighboring lines are context only. Never treat them as a validated fact.
    context = [
        dict(line=k, text=text)
        for k, (p, text) in records.items()
        if p == answer["page"] and n - 2 <= k <= n + 2 and n != k
    ]
    return dict(
        claim=claim,
        suggestion=answer["label"],
        page=answer["page"],
        line=n,
        source=answer["source"],
        context=context,
        review_required=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("model")
    parser.add_argument("claims", nargs="+")
    args = parser.parse_args()
    doc = g.kb.extract(args.file, args.model)
    print(
        json.dumps(
            dict(
                product=doc["model"],
                sha256=doc["sha256"],
                generator=g.kb.MODEL,
                reviews=[inspect(doc, q) for q in args.claims],
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
