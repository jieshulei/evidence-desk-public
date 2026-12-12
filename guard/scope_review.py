"""Side-by-side local review of a trusted text PDF. Three model calls per claim."""

import argparse, json
from pathlib import Path
from guard.scope_bench import prepare, review, g
from guard.scope_mask import select


def inspect(doc, product, claim):
    flat = review(doc["flat"], product, claim)
    scope = review(doc["scope"], product, claim)
    mask = select(doc["scope"], product, claim)
    return dict(
        product=product,
        claim=claim,
        sha256=doc["sha256"],
        model=g.kb.MODEL,
        review_required=True,
        answers=dict(
            flat=flat["label"],
            scope=scope["label"],
            checked=scope["checked"],
            mask=mask["checked"],
        ),
        flat=flat,
        scope=scope,
        mask=mask,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf", type=Path)
    p.add_argument("product")
    p.add_argument("claims", nargs="+")
    args = p.parse_args()
    doc = prepare(args.pdf)
    print(
        json.dumps(
            [inspect(doc, args.product, q) for q in args.claims],
            ensure_ascii=False,
            indent=2,
        )
    )
