"""Evidence for the three-minute demo: one normal check, one confusable claim,
one insufficient-material claim, and the block that fires after a material
changes version. Uses the same Workbench the page drives.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from evidence_core import verify_quote
from server import Workbench

ROOT = Path(__file__).resolve().parent

DEMO_CLAIMS = [
    {'id': 'normal', 'claim': 'X5 标配电池在 8K@30fps 下续航约 93 分钟',
     'point': '候选第一段就是带机型、电池与帧率的原文，可直接核对。'},
    {'id': 'confusable', 'claim': 'X5 拍摄的 8K 全景素材可以在手机 App 直接以 8K 导出',
     'point': '拍摄规格与 App 导出分属两份资料；App 那份写明 8K / 11K 素材不支持导出。'},
    {'id': 'insufficient', 'claim': 'X5 标配电池在 8K@60fps 下续航约 60 分钟',
     'point': '资料里没有 8K@60fps 档位，候选只会给出相邻档位，应记为资料不足。'},
]


def main():
    with tempfile.TemporaryDirectory() as directory:
        state = Workbench(Path(directory), ROOT / 'data/insta360_corpus.json')
        searches = []
        for item in DEMO_CLAIMS:
            result = state.search(item['claim'], 5)
            searches.append({'id': item['id'], 'claim': item['claim'], 'point': item['point'],
                             'snapshot_id': result['snapshot_id'], 'rule_hints': result['rule_hints'],
                             'candidates': [{'rank': index + 1, 'document_id': row['document_id'],
                                             'title': row['title'], 'version': row['version'],
                                             'paragraph': row['paragraph'], 'source_url': row.get('source_url'),
                                             'quote_verified': row['quote_verified'], 'text': row['text']}
                                            for index, row in enumerate(result['candidates'])]})

        state.add_document('续航补充说明', 'X5 标准电池 8K@30fps 续航约 93 分钟。')
        claim = '续航补充说明里 X5 标准电池 8K@30fps 续航约 93 分钟'
        first = state.search(claim, 5)
        candidate = first['candidates'][0]
        record = state.save_review(dict(claim=claim, decision='supports', candidate_ids=[candidate['id']],
                                        snapshot_id=first['snapshot_id']))
        state.add_document('续航补充说明', 'X5 标准电池 8K@30fps 续航改为约 95 分钟。')
        blocked = None
        try:
            state.save_review(dict(claim=claim, decision='supports', candidate_ids=[candidate['id']],
                                   snapshot_id=first['snapshot_id']))
        except ValueError as error:
            blocked = str(error)
        version_change = {
            'claim': claim, 'saved_record_id': record['id'], 'saved_snapshot_id': first['snapshot_id'],
            'old_candidate_still_verified': verify_quote(candidate, state.documents)['verified'],
            'resave_with_old_snapshot': blocked,
            'records_after_block': len(state.records()),
        }
    payload = {'searches': searches, 'version_change': version_change}
    output = ROOT / 'results/demo_walkthrough.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for item in searches:
        print(f"{item['id']}: {len(item['candidates'])} 段候选")
        for row in item['candidates'][:2]:
            print(f"   #{row['rank']} [{row['document_id']}] {row['text'][:90]}")
    print('换版拦截:', version_change['resave_with_old_snapshot'])
    print('旧引用仍可核验:', version_change['old_candidate_still_verified'])


if __name__ == '__main__':
    main()
