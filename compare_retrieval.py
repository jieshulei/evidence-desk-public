"""Compare retrieval modes on the same corpus, chunking and K.

Reports Hit@K and MRR@K per split, cold-start and warm query latency, and every
per-case rank. Cases whose material is insufficient are reported separately:
for them the question is not whether the right paragraph was found but whether
a confusable fragment was surfaced that a reviewer could mistake for support.
That count is a mechanical proxy, not a measured human error rate.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from evidence_core import load_demo
from server import Workbench

ROOT = Path(__file__).resolve().parent
MODES = ('baseline', 'numeric', 'dense', 'hybrid')
DENSE = {'dense', 'hybrid-base', 'hybrid'}


def validate(cases: list[dict], documents: list[dict]) -> None:
    families = {split: {case['source_family'] for case in cases if case['split'] == split}
                for split in ('development', 'test')}
    if families['development'] & families['test']:
        raise ValueError('development/test source_family 泄漏')
    by_id = {doc['id']: doc for doc in documents}
    for case in cases:
        if case['split'] not in families:
            raise ValueError(f"未知 split: {case['id']}")
        expected = case['expected_document_id']
        if expected is None:
            if not case.get('confusable_contains'):
                raise ValueError(f"资料不足案例需登记 confusable_contains: {case['id']}")
            continue
        doc = by_id.get(expected)
        if doc is None or doc['source_family'] != case['source_family'] or doc.get('role') != 'evidence':
            raise ValueError(f"评测目标或来源 family 不一致: {case['id']}")
        if case['expected_contains'] not in doc['content']:
            raise ValueError(f"expected_contains 不在该资料原文中: {case['id']}")


def measure(corpus: Path, cases: list[dict], mode: str, top_k: int, cold_cache: bool) -> dict:
    if mode in DENSE and cold_cache:
        shutil.rmtree(ROOT / '.runtime/semantic', ignore_errors=True)
    with tempfile.TemporaryDirectory() as directory:
        state = Workbench(Path(directory), corpus, retrieval_mode=mode)
        rows = []
        for case in cases:
            started = perf_counter()
            result = state.search(case['claim'], top_k)
            elapsed = (perf_counter() - started) * 1000
            expected = case['expected_document_id']
            ranks = [index + 1 for index, row in enumerate(result['candidates'])
                     if row['document_id'] == expected and case['expected_contains'] in row['text']] if expected else []
            confusable_rank = None
            if expected is None:
                confusable_rank = next((index + 1 for index, row in enumerate(result['candidates'])
                                        if case['confusable_contains'] in row['text']), None)
            rows.append({
                'id': case['id'], 'split': case['split'], 'risk': case['risk'], 'claim': case['claim'],
                'retrieval_eligible': expected is not None,
                'expected_rank': ranks[0] if ranks else None,
                'hit': bool(ranks) if expected else None,
                'confusable_rank': confusable_rank,
                'confusable_surfaced': confusable_rank is not None if expected is None else None,
                'candidate_count': len(result['candidates']),
                'all_quotes_verified': all(row['quote_verified'] for row in result['candidates']),
                'elapsed_ms': round(elapsed, 3),
            })
        details = state.retrieval_details()
    warm = [row['elapsed_ms'] for row in rows[1:]] or [rows[0]['elapsed_ms']]
    return {'mode': mode, 'retrieval_details': details, 'cold_ms': rows[0]['elapsed_ms'],
            'warm_median_ms': round(statistics.median(warm), 3),
            'warm_mean_ms': round(statistics.fmean(warm), 3),
            'warm_max_ms': round(max(warm), 3), 'results': rows}


def summarize(rows: list[dict]) -> dict:
    summary = {}
    for split in ('development', 'test', 'all'):
        selected = rows if split == 'all' else [row for row in rows if row['split'] == split]
        eligible = [row for row in selected if row['retrieval_eligible']]
        insufficient = [row for row in selected if not row['retrieval_eligible']]
        summary[split] = {
            'case_count': len(selected), 'retrieval_case_count': len(eligible),
            'hit_at_5': round(sum(row['hit'] for row in eligible) / len(eligible), 4) if eligible else None,
            'mrr_at_5': round(sum(1 / row['expected_rank'] for row in eligible if row['expected_rank']) / len(eligible), 4) if eligible else None,
            'insufficient_case_count': len(insufficient),
            'false_confirmation_risk_count': sum(1 for row in insufficient if row['confusable_surfaced']),
            'insufficient_ids': [row['id'] for row in insufficient if row['confusable_surfaced']],
            'all_quotes_verified': all(row['all_quotes_verified'] for row in selected),
        }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus', type=Path, default=ROOT / 'data/insta360_corpus.json')
    parser.add_argument('--cases', type=Path, default=ROOT / 'data/insta360_eval_cases.json')
    parser.add_argument('--modes', nargs='+', default=list(MODES))
    parser.add_argument('--top-k', type=int, default=5)
    parser.add_argument('--embed-model', default=None, help='写入 EVIDENCE_EMBED_MODEL，用于向量类模式')
    parser.add_argument('--keep-cache', action='store_true', help='不清理向量缓存，冷启动耗时会偏低')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.embed_model:
        os.environ['EVIDENCE_EMBED_MODEL'] = args.embed_model
    documents = load_demo(args.corpus)
    cases = json.loads(args.cases.read_text(encoding='utf-8'))['cases']
    validate(cases, documents)
    runs = [measure(args.corpus, cases, mode, args.top_k, not args.keep_cache) for mode in args.modes]
    payload = {'corpus': str(args.corpus), 'cases': str(args.cases), 'top_k': args.top_k,
               'case_count': len(cases), 'embed_model': os.environ.get('EVIDENCE_EMBED_MODEL'),
               'cold_cache': not args.keep_cache,
               'limitations': ['案例为自拟文案，24 条，样本很小，不代表真实业务准确率。',
                               '冷启动耗时包含首次构建向量索引与模型加载；热查询为同一进程内后续查询的中位数。',
                               '误确认风险是机械代理：资料不足案例中，易混淆片段进入前五即计数，不等于真人误判率。'],
               'runs': [{**run, 'summary': summarize(run['results'])} for run in runs]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"{'mode':<10}{'split':<12}{'Hit@5':>8}{'MRR@5':>8}{'cold ms':>10}{'warm ms':>10}{'误确认':>7}")
    for run in payload['runs']:
        for split in ('development', 'test', 'all'):
            row = run['summary'][split]
            print(f"{run['mode']:<10}{split:<12}{row['hit_at_5']:>8}{row['mrr_at_5']:>8}"
                  f"{run['cold_ms']:>10}{run['warm_median_ms']:>10}{row['false_confirmation_risk_count']:>7}")


if __name__ == '__main__':
    main()
