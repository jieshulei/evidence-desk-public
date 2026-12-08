"""Before/after check for the table-conversion bottleneck.

For every claim with registered evidence, this reports whether the decisive
fragment reached the top-k and whether the same paragraph still carries the
model or column label that ties the number to a product or a mode. A paragraph
that has the number but not the label is the failure this comparison is about:
the reviewer cannot tell which model or which column the value belongs to.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from server import Workbench

ROOT = Path(__file__).resolve().parent


def check(corpus: Path, claims: list[dict], mode: str, top_k: int) -> list[dict]:
    with tempfile.TemporaryDirectory() as directory:
        state = Workbench(data_dir=Path(directory), corpus_path=corpus, retrieval_mode=mode)
        rows = []
        for item in claims:
            result = state.search(item['claim'], top_k)
            entries = []
            for evidence in item['expected_evidence']:
                hit = next((index + 1 for index, row in enumerate(result['candidates'])
                            if row['document_id'] == evidence['document_id']
                            and evidence['decisive'] in row['text']), None)
                with_context = None
                if hit is not None:
                    row = result['candidates'][hit - 1]
                    with_context = evidence['context'] in row['text']
                entries.append({'document_id': evidence['document_id'], 'decisive': evidence['decisive'],
                                'context': evidence['context'], 'rank': hit, 'context_present': with_context})
            rows.append({'id': item['id'], 'claim': item['claim'], 'evidence': entries,
                         'candidate_count': len(result['candidates'])})
        return rows


def summarize(rows: list[dict]) -> dict:
    registered = [entry for row in rows for entry in row['evidence']]
    found = [entry for entry in registered if entry['rank'] is not None]
    return {'evidence_registered': len(registered), 'decisive_in_top_k': len(found),
            'decisive_with_context': sum(1 for entry in found if entry['context_present']),
            'decisive_without_context': sum(1 for entry in found if not entry['context_present'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', type=Path, default=ROOT / 'data/insta360_corpus_row.json')
    parser.add_argument('--after', type=Path, default=ROOT / 'data/insta360_corpus.json')
    parser.add_argument('--claims', type=Path, default=ROOT / 'data/insta360_review_claims.json')
    parser.add_argument('--retrieval-mode', default='baseline')
    parser.add_argument('--top-k', type=int, default=5)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    claims = json.loads(args.claims.read_text(encoding='utf-8'))['claims']
    before = check(args.before, claims, args.retrieval_mode, args.top_k)
    after = check(args.after, claims, args.retrieval_mode, args.top_k)
    payload = {'retrieval_mode': args.retrieval_mode, 'top_k': args.top_k,
               'before': {'corpus': str(args.before), 'summary': summarize(before), 'claims': before},
               'after': {'corpus': str(args.after), 'summary': summarize(after), 'claims': after}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for name in ('before', 'after'):
        print(name, payload[name]['summary'])
    for claim_before, claim_after in zip(before, after):
        for entry_before, entry_after in zip(claim_before['evidence'], claim_after['evidence']):
            print(f"{claim_before['id']} {entry_before['document_id']}: "
                  f"前 rank={entry_before['rank']} 带上下文={entry_before['context_present']} → "
                  f"后 rank={entry_after['rank']} 带上下文={entry_after['context_present']}")


if __name__ == '__main__':
    main()
