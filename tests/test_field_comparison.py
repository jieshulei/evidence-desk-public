"""口径对照：服务端复核、可选留痕、失效规则与旧记录兼容。"""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from evidence_core import paragraphs, make_document
from field_hints import extract_field_hints
from server import MAX_COMPARISON_FIELDS, Workbench, build_field_hints, verify_comparison_fields

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'scope_probe_20261125'
CONTENT = (
    f'{TOKEN} 本段含两条独立记录。\n'
    'val_best.v_accuracy = 0.842\n'
    'test.test_accuracy = 0.856\n'
    '[0].dataset = "subset-north"\n'
    '[0].subset_size = 200\n'
    '[0].accuracy.model_c = 0.91\n'
    '[1].dataset = "subset-south"\n'
    '[1].subset_size = 200\n'
    '[1].accuracy.model_d = 0.885\n'
    'accuracy.unscoped = 0.77\n'
)
GROUP = 'upload:字段材料.md'


class FieldComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        shutil.copyfile(ROOT / 'data/demo_corpus.json', self.data_dir / 'demo_corpus.json')
        self.state = Workbench(self.data_dir)
        self.state.import_documents([dict(title='字段材料.md', content=CONTENT, page=1)], GROUP)

    def tearDown(self):
        self.temp.cleanup()

    def result_and_hint(self, claim=TOKEN, title='字段材料.md'):
        result = self.state.search(claim)
        candidate = next(c for c in result['candidates'] if c['title'] == title)
        hint = build_field_hints(result['candidates'])[candidate['id']]
        return result, hint

    @staticmethod
    def identity(hint, key, occurrence=0):
        fields = [f for f in hint['fields'] if f['key'] == key]
        field = fields[occurrence]
        return {'candidate_id': hint['candidate_id'], 'start': field['start'],
                'end': field['end'], 'line': field['line']}

    @staticmethod
    def by_key(hint, key):
        return next(f for f in hint['fields'] if f['key'] == key)

    def save(self, result, selection=None, **kwargs):
        data = dict(claim=result['claim'], snapshot_id=result['snapshot_id'],
                    top_k=result['top_k'], decision='pending', candidate_ids=[],
                    note='人工备注', revised_claim='修订后的表述')
        if selection is not None:
            data['field_comparison'] = {'fields': selection}
        data.update(kwargs)
        return self.state.save_review(data)

    def test_two_verified_fields_are_saved_with_server_side_evidence(self):
        result, hint = self.result_and_hint()
        val = self.by_key(hint, 'val_best.v_accuracy')
        test = self.by_key(hint, 'test.test_accuracy')
        record = self.save(result, [self.identity(hint, 'val_best.v_accuracy'),
                                    self.identity(hint, 'test.test_accuracy')])
        comparison = record['field_comparison']
        self.assertEqual(len(comparison['fields']), MAX_COMPARISON_FIELDS)
        self.assertEqual([f['line'] for f in comparison['fields']], [val['line'], test['line']])
        self.assertEqual([f['scope_text'] for f in comparison['fields']],
                         ['验证集准确率', '测试集准确率'])
        self.assertEqual([f['value'] for f in comparison['fields']], ['0.842', '0.856'])
        parent_ids = comparison['parent_candidate_ids']
        self.assertEqual(parent_ids, [hint['candidate_id']])
        self.assertIn(parent_ids[0], [c['id'] for c in record['candidate_snapshots']])
        for field, expected in zip(comparison['fields'], (val, test)):
            self.assertEqual(field['candidate_id'], hint['candidate_id'])
            self.assertEqual(field['title'], '字段材料.md')
            self.assertEqual(field['version'], hint['version'])
            self.assertEqual(field['document_hash'], hint['document_hash'])
            self.assertEqual((field['start'], field['end']), (expected['start'], expected['end']))
            self.assertEqual(CONTENT[field['start']:field['end']], field['line'])
            self.assertNotIn('field_hints', next(c for c in record['candidate_snapshots']
                                                 if c['id'] == field['candidate_id']))
        self.assertEqual(record['decision_by'], 'user')
        self.assertEqual(record['decision'], 'pending')
        self.assertEqual(record['revised_claim'], '修订后的表述')
        self.assertEqual(record['note'], '人工备注')
        self.assertIn('人工确认', comparison['scope_note'])
        self.assertEqual(self.state.records()[0]['field_comparison']['fields'][0]['line'], val['line'])

    def test_ordinary_save_keeps_original_structure(self):
        result, hint = self.result_and_hint()
        candidate_id = result['candidates'][0]['id']
        record = self.save(result, candidate_ids=[candidate_id], decision='partial')
        self.assertNotIn('field_comparison', record)
        self.assertEqual([c['id'] for c in record['candidate_snapshots']], [candidate_id])
        self.assertEqual(record['decision'], 'partial')
        self.assertEqual(set(record), {'id', 'created_at', 'claim', 'decision', 'decision_by', 'note',
                                       'revised_claim', 'candidate_snapshots', 'retrieval_mode',
                                       'snapshot_id', 'documents_revision', 'top_k', 'disclosure'})

    def test_partial_and_extra_selections_are_refused(self):
        result, hint = self.result_and_hint()
        one = self.identity(hint, 'val_best.v_accuracy')
        three = [one, self.identity(hint, 'test.test_accuracy'),
                 self.identity(hint, '[0].subset_size')]
        for selection in ([one], three, []):
            with self.subTest(size=len(selection)), self.assertRaises(ValueError) as caught:
                self.save(result, selection)
            self.assertIn('2 条原文字段', str(caught.exception))
        self.assertFalse(self.state.records_path.exists())

    def test_duplicate_identity_is_refused(self):
        result, hint = self.result_and_hint()
        same = self.identity(hint, 'val_best.v_accuracy')
        with self.assertRaises(ValueError) as caught:
            self.save(result, [same, dict(same)])
        self.assertIn('两条不同', str(caught.exception))
        self.assertFalse(self.state.records_path.exists())

    def test_forged_identities_are_refused(self):
        result, hint = self.result_and_hint()
        good = self.identity(hint, 'val_best.v_accuracy')
        other = self.identity(hint, 'test.test_accuracy')
        cases = [
            [dict(good, candidate_id='p-forged'), other],
            [dict(good, start=good['end'] - 1), other],
            [dict(good, start=True), other],
            [dict(good, end=str(good['end'])), other],
            [dict(good, start=good['end'], end=good['start']), other],
            [dict(good, line='val_best.v_accuracy = 0.999'), other],
            [{'candidate_id': hint['candidate_id']}, other],
        ]
        for selection in cases:
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.save(result, selection)
        self.assertFalse(self.state.records_path.exists())

    def test_malformed_comparison_payload_is_refused(self):
        result, _ = self.result_and_hint()
        for payload in ('not-an-object', {'fields': 'no'}, {'fields': [1, 2]},
                        {'fields': [None, None]}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.state.save_review(dict(claim=result['claim'], snapshot_id=result['snapshot_id'],
                                            top_k=result['top_k'], decision='pending', candidate_ids=[],
                                            field_comparison=payload))
        self.assertFalse(self.state.records_path.exists())

    def test_client_cannot_override_server_verified_metadata(self):
        result, hint = self.result_and_hint()
        forged = dict(self.identity(hint, 'val_best.v_accuracy'),
                      title='伪造来源', version='v-forged', group='伪造分组',
                      line='val_best.v_accuracy = 0.842')
        record = self.save(result, [forged, self.identity(hint, 'test.test_accuracy')])
        first = record['field_comparison']['fields'][0]
        self.assertEqual(first['title'], '字段材料.md')
        self.assertEqual(first['version'], hint['version'])
        self.assertNotIn('伪造', json.dumps(first, ensure_ascii=False))

    def test_stale_snapshot_blocks_comparison_and_writes_nothing(self):
        result, hint = self.result_and_hint()
        selection = [self.identity(hint, 'val_best.v_accuracy'),
                     self.identity(hint, 'test.test_accuracy')]
        self.state.import_documents(
            [dict(title='字段材料.md', content=CONTENT.replace('0.842', '0.941'), page=1)], GROUP)
        with self.assertRaises(ValueError) as caught:
            self.save(result, selection)
        self.assertIn('过期', str(caught.exception))
        self.assertFalse(self.state.records_path.exists())

    def test_fields_must_belong_to_current_result(self):
        result, hint = self.result_and_hint()
        selection = [self.identity(hint, 'val_best.v_accuracy'),
                     self.identity(hint, 'test.test_accuracy')]
        other = self.state.search('zzzq placeholder token')
        self.assertEqual(other['candidates'], [])
        with self.assertRaises(ValueError) as caught:
            self.state.save_review(dict(claim=other['claim'], snapshot_id=other['snapshot_id'],
                                        top_k=other['top_k'], decision='pending', candidate_ids=[],
                                        field_comparison={'fields': selection}))
        self.assertIn('不在当前检索结果', str(caught.exception))
        self.assertFalse(self.state.records_path.exists())

    def test_cross_candidate_fields_keep_separate_sources(self):
        second = f'{TOKEN} 第二份独立材料。\ntest.test_accuracy = 0.888\n'
        self.state.import_documents([dict(title='第二份.md', content=second, page=1)], 'upload:第二份.md')
        result = self.state.search(TOKEN)
        hints = build_field_hints(result['candidates'])
        source_a = next(h for h in hints.values() if any(f['key'] == 'val_best.v_accuracy' for f in h['fields']))
        source_b = next(h for h in hints.values() if any(f['key'] == 'test.test_accuracy' and f['value'] == '0.888'
                                                         for f in h['fields']))
        selection = [self.identity(source_a, 'val_best.v_accuracy'),
                     self.identity(source_b, 'test.test_accuracy')]
        record = self.save(result, selection)
        fields = record['field_comparison']['fields']
        self.assertNotEqual(fields[0]['candidate_id'], fields[1]['candidate_id'])
        self.assertEqual(fields[0]['title'], '字段材料.md')
        self.assertEqual(fields[1]['title'], '第二份.md')
        self.assertEqual(fields[1]['line'], 'test.test_accuracy = 0.888')
        self.assertEqual(len(record['candidate_snapshots']), 2)
        self.assertIn('人工确认', record['field_comparison']['scope_note'])

    def test_cross_candidate_forged_span_is_refused(self):
        result, hint = self.result_and_hint()
        selection = [self.identity(hint, 'val_best.v_accuracy'),
                     dict(self.identity(hint, 'test.test_accuracy'), start=hint['fields'][0]['start'])]
        with self.assertRaises(ValueError):
            self.save(result, selection)
        self.assertFalse(self.state.records_path.exists())

    def test_unknown_scope_and_group_are_preserved(self):
        _, hint = self.result_and_hint()
        val = self.by_key(hint, 'val_best.v_accuracy')
        sample = self.by_key(hint, '[0].subset_size')
        accuracy = self.by_key(hint, '[0].accuracy.model_c')
        self.assertEqual(val['scope_text'], '验证集准确率')
        self.assertEqual(val['scope_status'], 'explicit')
        self.assertEqual(sample['scope_text'], '子集样本数')
        self.assertEqual(sample['group'], '[0] · subset-north')
        self.assertEqual(accuracy['scope_text'], '范围待核对')
        self.assertEqual(accuracy['scope_status'], 'unknown')
        self.assertNotIn('accuracy.unscoped', [f['key'] for f in hint['fields']])

    def test_duplicate_lines_with_non_bmp_keep_distinct_spans(self):
        content = ('🧪 non_bmp_duplicate_20261125\n'
                   '[0].subset_size = 200\n'
                   '[0].accuracy.model_c = 0.910\n'
                   '[0].accuracy.model_c = 0.910\n')
        self.state.import_documents([dict(title='重复字段.md', content=content, page=1)], 'upload:重复字段.md')
        result = self.state.search('non_bmp_duplicate_20261125')
        candidate = next(c for c in result['candidates'] if c['title'] == '重复字段.md')
        hint = build_field_hints(result['candidates'])[candidate['id']]
        duplicates = [f for f in hint['fields'] if f['line'] == '[0].accuracy.model_c = 0.910']
        self.assertEqual(len(duplicates), 2)
        self.assertNotEqual(duplicates[0]['start'], duplicates[1]['start'])
        self.assertNotEqual(duplicates[0]['field_id'], duplicates[1]['field_id'])
        for field in duplicates:
            self.assertEqual(candidate['text'][field['start'] - candidate['start']:
                                                field['end'] - candidate['start']], field['line'])
        selection = [dict(candidate_id=hint['candidate_id'], start=f['start'], end=f['end'], line=f['line'])
                     for f in duplicates]
        record = self.save(result, selection)
        saved = record['field_comparison']['fields']
        self.assertEqual([f['line'] for f in saved], [duplicates[0]['line'], duplicates[1]['line']])
        self.assertEqual([f['start'] for f in saved], [duplicates[0]['start'], duplicates[1]['start']])

    def test_unverified_candidate_fields_are_not_eligible(self):
        result, hint = self.result_and_hint()
        candidates = [dict(c) for c in result['candidates']]
        for candidate in candidates:
            candidate['quote_verified'] = False
        self.assertEqual(build_field_hints(candidates), {})
        with self.assertRaises(ValueError):
            verify_comparison_fields({'fields': [self.identity(hint, 'val_best.v_accuracy'),
                                                 self.identity(hint, 'test.test_accuracy')]},
                                    {'candidates': candidates}, {})

    def test_legacy_records_remain_readable_and_are_not_rewritten(self):
        legacy = {'id': 'legacy-record', 'created_at': '2026-10-24T10:00:00+00:00',
                  'claim': '旧记录', 'decision': 'pending', 'decision_by': 'user',
                  'note': '', 'revised_claim': '', 'candidate_snapshots': [],
                  'retrieval_mode': 'baseline', 'snapshot_id': 'legacy',
                  'documents_revision': 'legacy', 'top_k': 5,
                  'disclosure': '用户核对记录，不代表系统自动证明事实。'}
        self.state.records_path.write_text(json.dumps([legacy], ensure_ascii=False), encoding='utf-8')
        result, hint = self.result_and_hint()
        self.save(result, [self.identity(hint, 'val_best.v_accuracy'),
                           self.identity(hint, 'test.test_accuracy')])
        loaded = self.state.records()
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0], legacy)
        self.assertNotIn('field_comparison', loaded[0])
        self.assertEqual(len(loaded[1]['field_comparison']['fields']), 2)

    def test_extraction_stays_bounded_and_codepoint_exact(self):
        doc = make_document(CONTENT, '字段材料.md', 'v1', 'evidence', document_id='scope-doc')
        paragraph = paragraphs(doc)[0]
        hint = extract_field_hints(paragraph)
        for field in hint['fields']:
            self.assertEqual(paragraph['text'][field['start'] - paragraph['start']:
                                                field['end'] - paragraph['start']], field['line'])
            self.assertTrue(field['field_id'].startswith(paragraph['id'] + ':'))
        self.assertEqual(len(hint['fields']), 6)


if __name__ == '__main__':
    unittest.main()
