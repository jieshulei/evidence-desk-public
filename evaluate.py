"""Evaluate lexical retrieval and mechanical citations, never entailment."""
import argparse
import json
from pathlib import Path
from evidence_core import load_demo, search_evidence, verify_quote


def evaluate(corpus_path=None, cases_path=None, top_k=3):
    root = Path(__file__).resolve().parent
    docs = load_demo(corpus_path or root / 'data/demo_corpus.json')
    data = json.loads(Path(cases_path or root / 'data/eval_cases.json').read_text(encoding='utf-8'))
    families = {split: {c['source_family'] for c in data['cases'] if c['split'] == split}
                for split in ('development', 'test')}
    if families['development'] & families['test']:
        raise ValueError('development/test source_family 泄漏')
    for case in data['cases']:
        if case['split'] not in families:
            raise ValueError('未知评测 split')
        expected = case['expected_document_id']
        if expected is not None and not any(doc.get('id') == expected
                and doc.get('source_family') == case['source_family']
                and doc.get('role') == 'evidence'
                and case['expected_contains'] in doc['content'] for doc in docs):
            raise ValueError(f"评测目标或来源 family 不一致: {case['id']}")
    results = []
    for case in data['cases']:
        candidates = search_evidence(case['claim'], docs, top_k)['candidates']
        expected = case['expected_document_id']
        ranks = [i + 1 for i, row in enumerate(candidates)
                 if row['document_id'] == expected and case['expected_contains'] in row['text']] if expected else []
        results.append({'id': case['id'], 'split': case['split'], 'source_family': case['source_family'],
                        'risk': case['risk'], 'retrieval_eligible': expected is not None,
                        'expected_rank': ranks[0] if ranks else None,
                        'retrieval_hit': bool(ranks) if expected else None,
                        'all_quotes_verified': all(verify_quote(row, docs)['verified'] for row in candidates),
                        'candidate_count': len(candidates),
                        'verified_quote_count': sum(verify_quote(row, docs)['verified'] for row in candidates),
                        'claim_source_excluded': all(row['document_id'] != 'claim-report' for row in candidates),
                        'all_candidates_unjudged': all(row['status'] == 'candidate' and 'support' not in row for row in candidates)})
    metrics = {}
    for split in ('development', 'test'):
        rows = [row for row in results if row['split'] == split]
        eligible = [row for row in rows if row['retrieval_eligible']]
        metrics[split] = {'case_count': len(rows), 'retrieval_case_count': len(eligible),
                          f'hit_at_{top_k}': sum(row['retrieval_hit'] for row in eligible) / len(eligible) if eligible else None,
                          f'mrr_at_{top_k}': sum(1 / row['expected_rank'] if row['expected_rank'] else 0 for row in eligible) / len(eligible) if eligible else None,
                          'exact_quote_check_pass_cases': sum(row['all_quotes_verified'] for row in rows),
                          'returned_quote_count': sum(row['candidate_count'] for row in rows),
                          'verified_quote_count': sum(row['verified_quote_count'] for row in rows),
                          'all_claim_sources_excluded': all(row['claim_source_excluded'] for row in rows),
                          'all_candidates_unjudged': all(row['all_candidates_unjudged'] for row in rows)}
    return {'dataset': 'controlled_synthetic_v1', 'top_k': top_k, 'source_family_disjoint': True,
            'limitations': ['受控合成样例，样本很少，非真实用户任务准确率。',
                            '测试来源按 family 隔离，但开发者已经可见测试集；不是盲测。',
                            '只评估指定段落进入候选和精确回引，不评估语义支持准确率、来源可信度或幻觉消除。',
                            '无候选不代表不存在依据，词面检索可能漏掉同义表达。'],
            'metrics': metrics, 'results': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    parser.add_argument('--top-k', type=int, default=3)
    args = parser.parse_args()
    result = evaluate(top_k=args.top_k)
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + '\n', encoding='utf-8')
    print(serialized)
