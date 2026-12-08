"""Run review claims through the workbench retrieval path and dump the candidates.

Uses the same ``Workbench.search`` the page calls, so a trial run and a click in
the browser produce the same candidates. Nothing here decides whether a claim is
supported; it only records what the reviewer would be shown.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from time import perf_counter

from server import Workbench

ROOT = Path(__file__).resolve().parent


def run(corpus: Path, claims: Path, mode: str, top_k: int, data_dir: Path) -> dict:
    state = Workbench(data_dir=data_dir, corpus_path=corpus, retrieval_mode=mode)
    items = json.loads(claims.read_text(encoding='utf-8'))['claims']
    results = []
    for item in items:
        started = perf_counter()
        result = state.search(item['claim'], top_k)
        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        results.append({
            'id': item['id'], 'claim': item['claim'], 'risk': item['risk'],
            'expected_decision': item['expected_decision'],
            'retrieval_mode': result['retrieval_mode'], 'snapshot_id': result['snapshot_id'],
            'documents_revision': result['documents_revision'],
            'elapsed_ms': elapsed_ms, 'timing': result.get('timing'),
            'rule_hints': result['rule_hints'],
            'candidates': [{
                'rank': index + 1, 'id': row['id'], 'document_id': row['document_id'],
                'title': row['title'], 'version': row['version'], 'paragraph': row['paragraph'],
                'start': row['start'], 'end': row['end'], 'score': row.get('score'),
                'quote_verified': row['quote_verified'], 'source_url': row.get('source_url'),
                'text': row['text'],
            } for index, row in enumerate(result['candidates'])],
        })
    return {'corpus': str(corpus), 'claims': str(claims), 'retrieval_mode': mode,
            'top_k': top_k, 'documents_revision': results[0]['documents_revision'] if results else None,
            'results': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus', type=Path, default=ROOT / 'data/insta360_corpus.json')
    parser.add_argument('--claims', type=Path, default=ROOT / 'data/insta360_review_claims.json')
    parser.add_argument('--retrieval-mode', default='baseline')
    parser.add_argument('--top-k', type=int, default=5)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        payload = run(args.corpus, args.claims, args.retrieval_mode, args.top_k, Path(directory))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"{len(payload['results'])} 条文案，模式 {args.retrieval_mode}，写入 {args.output}")


if __name__ == '__main__':
    main()
