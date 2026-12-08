import copy
import sys
import unittest
import tempfile
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evidence_core import (BM25Index, MAX_CLAIM_CHARS, MAX_DOCUMENT_CHARS, MAX_DOCUMENTS,
                           load_demo, make_document, numeric_tokens, paragraphs, search_evidence, tokenize, verify_quote)
from evaluate import evaluate


class EvidenceCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = load_demo(ROOT / 'data/demo_corpus.json')

    def test_number_and_negation_never_auto_support(self):
        for claim in ('青桐分类实验准确率达到 95%', '红杉支持自动发送邮件', '白榆缓存已经实施', '青桐在所有任务上表现更好'):
            with self.subTest(claim=claim):
                result = search_evidence(claim, self.docs)
                self.assertTrue(result['candidates'])
                for row in result['candidates']:
                    self.assertEqual(row['status'], 'candidate')
                    self.assertNotIn('support', row)
                    self.assertTrue(row['quote_verified'])

    def test_claim_sources_excluded_even_exact_match(self):
        claim = make_document('量子菠萝指标已达到 99%', '报告', role='claim')
        result = search_evidence('量子菠萝指标已达到 99%', [claim])
        self.assertEqual(result['status'], 'no_candidates')
        self.assertEqual(result['candidates'], [])

    def test_quote_tamper_and_changed_version_rejected(self):
        candidate = search_evidence('青桐分类实验', self.docs)['candidates'][0]
        for field, value in (('text', '篡改'), ('start', -1), ('version', 'unknown'), ('document_hash', 'bad'), ('paragraph', 99), ('page', 99)):
            with self.subTest(field=field):
                self.assertFalse(verify_quote(dict(candidate, **{field: value}), self.docs)['verified'])
        changed = copy.deepcopy(self.docs)
        for doc in changed:
            if doc['id'] == candidate['document_id']:
                doc['content'] += '\n新增内容'
        self.assertFalse(verify_quote(candidate, changed)['verified'])

    def test_offsets_exact_with_crlf_spaces_and_emoji(self):
        text = '  第一段🙂文本。\r\n同一段第二行。  \r\n\r\n  第二段原文。 \r\n'
        doc = make_document(text, '偏移测试')
        rows = paragraphs(doc)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(text[row['start']:row['end']], row['text'])
            self.assertTrue(verify_quote(row, [doc])['verified'])

    def test_index_deterministic_and_identity_version_sensitive(self):
        self.assertEqual(search_evidence('检索 测试 准确率', self.docs), search_evidence('检索 测试 准确率', list(reversed(self.docs))))
        self.assertNotEqual(paragraphs(self.docs[0])[0]['id'], paragraphs(dict(self.docs[0], version='v2'))[0]['id'])

    def test_empty_and_resource_limits(self):
        for claim in ('', '  ', '!!!', 'a' * (MAX_CLAIM_CHARS + 1), None):
            with self.subTest(claim=str(claim)[:20]), self.assertRaises(ValueError):
                search_evidence(claim, self.docs)
        for k in (0, -1, 21, True, 2.5):
            with self.subTest(k=k), self.assertRaises(ValueError):
                search_evidence('测试', self.docs, k)
        with self.assertRaises(ValueError):
            make_document('a' * (MAX_DOCUMENT_CHARS + 1), '超限')
        with self.assertRaises(ValueError):
            BM25Index([dict(self.docs[0], id=str(i)) for i in range(MAX_DOCUMENTS + 1)])
        with self.assertRaises(ValueError):
            BM25Index([make_document('a' * MAX_DOCUMENT_CHARS, str(i)) for i in range(5)])
        with self.assertRaises(ValueError):
            BM25Index([self.docs[0], self.docs[0]])

    def test_optional_per_document_diversity_cap_preserves_scores_quotes_and_claim_exclusion(self):
        claim = '青岚指标 alpha beta gamma delta'
        repeated_text = '青岚指标 alpha beta gamma delta alpha beta gamma delta alpha beta gamma delta 证据。'
        crowded = make_document('\n\n'.join([repeated_text] * 5), '重复来源', document_id='repeat')
        second = make_document('青岚指标 alpha beta gamma delta。', '第二来源', document_id='second')
        claim_source = make_document(claim, '待审主张', role='claim', document_id='claim-source')
        docs = [crowded, second, claim_source]
        baseline = search_evidence(claim, docs, top_k=3)
        self.assertEqual([row['document_id'] for row in baseline['candidates']], ['repeat'] * 3)
        self.assertIsNone(baseline['ranking']['max_per_document'])
        limited = search_evidence(claim, docs, top_k=3, max_per_document=1)
        self.assertEqual([row['document_id'] for row in limited['candidates']], ['repeat', 'second'])
        self.assertEqual(limited['ranking']['max_per_document'], 1)
        self.assertTrue(any('最多 1 个段落' in notice for notice in limited['notices']))
        self.assertEqual(limited['candidates'][0]['score'], baseline['candidates'][0]['score'])
        self.assertEqual(limited['candidates'][0]['id'], baseline['candidates'][0]['id'])
        self.assertTrue(all(row['quote_verified'] and verify_quote(row, docs)['verified'] for row in limited['candidates']))
        self.assertNotIn('claim-source', [row['document_id'] for row in limited['candidates']])
        self.assertEqual(search_evidence(claim, docs, 3)['candidates'], baseline['candidates'])
        for invalid in (0, -1, True, 1.5, '1'):
            with self.subTest(max_per_document=invalid), self.assertRaises(ValueError):
                search_evidence(claim, docs, max_per_document=invalid)

    def test_fixed_field_aliases_match_unknown_fields_without_changing_quotes_or_judgment(self):
        test_doc = make_document('eval_test_accuracy = 73%', 'unseen_snapshot_alpha.json', document_id='snapshot-alpha')
        validation_doc = make_document('v_accuracy = 86%', 'unseen_snapshot_beta.json', document_id='snapshot-beta')
        pretrained_doc = make_document('pretrained = true\naccuracy = 73%', 'calibration_alpha.json', document_id='pretrained-record')
        finetuned_doc = make_document('finetuned = true\naccuracy = 86%', 'calibration_beta.json', document_id='finetuned-record')
        claim_doc = make_document('未微调准确率 73%', '待审输入', role='claim', document_id='claim-alias')
        docs = [test_doc, validation_doc, pretrained_doc, finetuned_doc, claim_doc]
        baseline = BM25Index(docs, field_aliases=False)
        aliased = BM25Index(docs, field_aliases=True)
        self.assertEqual(baseline.search('测试集准确率')['candidates'], [])
        test_result = aliased.search('测试集准确率')
        validation_result = aliased.search('验证集准确率')
        self.assertEqual(test_result['candidates'][0]['document_id'], 'snapshot-alpha')
        self.assertEqual(validation_result['candidates'][0]['document_id'], 'snapshot-beta')
        negative_result = aliased.search('未微调准确率 73%')
        self.assertEqual(negative_result['candidates'][0]['document_id'], 'pretrained-record')
        self.assertNotIn('claim-alias', [row['document_id'] for row in negative_result['candidates']])
        self.assertNotIn('support', negative_result)
        self.assertTrue(all(row['status'] == 'candidate' for row in negative_result['candidates']))
        source_by_id = {doc['id']: doc for doc in docs}
        for result in (test_result, validation_result, negative_result):
            for row in result['candidates']:
                original = source_by_id[row['document_id']]['content']
                self.assertEqual(original[row['start']:row['end']], row['text'])
                self.assertTrue(verify_quote(row, docs)['verified'])
        self.assertTrue(negative_result['ranking']['field_aliases'])
        for invalid in (0, 1, None, 'yes'):
            with self.subTest(field_aliases=invalid), self.assertRaises(ValueError):
                BM25Index(docs, field_aliases=invalid)
        with self.assertRaises(ValueError):
            search_evidence('测试集准确率', docs, field_aliases=1)

    def test_no_overlap_returns_empty(self):
        self.assertEqual(search_evidence('zzzznonexistenttoken', self.docs)['candidates'], [])

    def test_same_document_different_versions_resolved_exactly(self):
        older = make_document('旧版原文准确率为 60%。', '版本', version='1', document_id='same')
        newer = make_document('新版原文准确率为 70%。', '版本', version='2', document_id='same')
        for row in search_evidence('原文准确率', [older, newer])['candidates']:
            self.assertTrue(verify_quote(row, [older, newer])['verified'])

    def test_lexical_tokenizer_limits_explicit(self):
        self.assertEqual(tokenize('中文测试 BM25 75%'), ['中文', '文测', '测试', 'bm25', '75'])

    def test_evaluation_has_disjoint_families_and_honest_metrics(self):
        result = evaluate()
        self.assertTrue(result['source_family_disjoint'])
        self.assertGreaterEqual(len(result['results']), 12)
        for split in ('development', 'test'):
            self.assertTrue(result['metrics'][split]['all_claim_sources_excluded'])
            self.assertTrue(result['metrics'][split]['all_candidates_unjudged'])
        self.assertNotIn('semantic_accuracy', result['metrics'])

    def test_evaluation_rejects_family_leakage_and_wrong_mapping(self):
        original = json.loads((ROOT / 'data/eval_cases.json').read_text(encoding='utf-8'))
        for field, value in (('source_family', 'dev-classification'), ('expected_document_id', 'does-not-exist')):
            data = copy.deepcopy(original)
            data['cases'][6][field] = value
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'cases.json'
                path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
                with self.assertRaises(ValueError):
                    evaluate(cases_path=path)


class NumericModeTests(unittest.TestCase):
    """numeric 只增补检索词项；默认关闭时不得改变任何既有行为。"""

    def test_default_off_is_identical_to_baseline(self):
        from evidence_core import retrieval_tokens
        for text in ('准确率 50.67%', 'qwen2.5:1.5b 版本 1.2.3', '测试集 accuracy = 0.856'):
            self.assertEqual(retrieval_tokens(text, False), tokenize(text))
            self.assertEqual(retrieval_tokens(text, True), retrieval_tokens(text, True, False))

    def test_sign_is_preserved_and_not_merged(self):
        self.assertIn('#dec:-0.5', numeric_tokens('-0.5'))
        self.assertIn('#dec:0.5', numeric_tokens('0.5'))
        self.assertNotIn('#dec:-0.5', numeric_tokens('0.5'))
        self.assertNotIn('#dec:0.5', numeric_tokens('-0.5'))

    def test_percent_decimal_and_percentage_point_stay_distinct(self):
        self.assertEqual(numeric_tokens('0.5%'), ['#pct:0.5', '#ratio:0.005'])
        self.assertEqual(numeric_tokens('0.5'), ['#dec:0.5'])
        self.assertEqual(numeric_tokens('42.5 个百分点'), ['#pp:42.5'])
        self.assertEqual(numeric_tokens('42.5%'), ['#pct:42.5', '#ratio:0.425'])

    def test_trailing_zeros_and_precision_merge_exactly(self):
        self.assertEqual(numeric_tokens('0.8560'), ['#dec:0.856'])
        self.assertEqual(numeric_tokens('0.856'), ['#dec:0.856'])
        self.assertEqual(numeric_tokens('0.50670'), numeric_tokens('0.5067'))
        self.assertEqual(numeric_tokens('1.234567890123456789'), ['#dec:1.234567890123456789'])

    def test_identifiers_versions_dates_ips_add_nothing(self):
        for text in ('qwen2.5:1.5b', 'version 1.2.3', '127.0.0.1', '2026-10-24', '12:30',
                     '1.5B', 'x86', 'lr = 2e-05', 'confusion[0][1]'):
            with self.subTest(text=text):
                self.assertEqual(numeric_tokens(text), [])

    def test_bare_number_becomes_ratio_only_inside_ratio_field(self):
        self.assertEqual(numeric_tokens('accuracy = 0.5067'), ['#dec:0.5067', '#ratio:0.5067'])
        self.assertEqual(numeric_tokens('test.test_accuracy = 0.856'), ['#dec:0.856', '#ratio:0.856'])
        self.assertEqual(numeric_tokens('sample = 0.5'), ['#dec:0.5'])
        self.assertEqual(numeric_tokens('accuracy = 50'), ['#dec:50'])
        self.assertEqual(numeric_tokens('accuracy = 1.5'), ['#dec:1.5'])

    def test_percent_query_matches_ratio_field_and_keeps_quotes_valid(self):
        doc = make_document('accuracy = 0.5067\ntest_n = 750', 'task2_pretrained.json', document_id='p-ret')
        other = make_document('sample = 0.5\nnote = 无相关记录', 'other.md', document_id='p-other')
        docs = [doc, other]
        baseline = search_evidence('准确率 50.67%', docs, top_k=2)
        numeric = search_evidence('准确率 50.67%', docs, top_k=2, numeric=True)
        self.assertEqual(baseline['candidates'], [])
        self.assertEqual(numeric['retrieval_mode'], 'numeric')
        self.assertEqual(numeric['ranking'], baseline['ranking'])
        self.assertEqual(numeric['candidates'][0]['document_id'], 'p-ret')
        for row in numeric['candidates']:
            self.assertTrue(verify_quote(row, docs)['verified'])
            source = doc if row['document_id'] == 'p-ret' else other
            self.assertEqual(source['content'][row['start']:row['end']], row['text'])

    def test_numeric_mode_does_not_change_spans_or_fragment_ids(self):
        doc = make_document('accuracy = 0.8560', 'x.json', document_id='p-span')
        before = [dict(row) for row in paragraphs(doc)]
        search_evidence('准确率 85.6%', [doc], numeric=True)
        after = [dict(row) for row in paragraphs(doc)]
        self.assertEqual(before, after)

    def test_numeric_flag_validation(self):
        docs = [make_document('accuracy = 0.5', 'a.md')]
        for invalid in (0, 1, None, 'yes'):
            with self.subTest(numeric=invalid), self.assertRaises(ValueError):
                BM25Index(docs, numeric=invalid)
        with self.assertRaises(ValueError):
            search_evidence('准确率', docs, numeric=1)
        with self.assertRaises(ValueError):
            numeric_tokens(None)


class NumericBoundaryFixTests(unittest.TestCase):
    """第二批修复：中文紧邻、中文前缀负号、中文字段与精度边界。"""

    def test_chinese_adjacent_percent_needs_no_space(self):
        expected = ['#pct:50.67', '#ratio:0.5067']
        for text in ('准确率50.67%', '准确率 50.67%', '准确率\u300050.67％', '准确率为50.67%'):
            with self.subTest(text=text):
                self.assertEqual(numeric_tokens(text), expected)

    def test_chinese_adjacent_percentage_point_needs_no_space(self):
        for text in ('提升42.5个百分点', '提升 42.5 个百分点', '提升42.5个百分点。'):
            with self.subTest(text=text):
                self.assertEqual(numeric_tokens(text), ['#pp:42.5'])

    def test_negative_sign_survives_chinese_context(self):
        for text in ('误差为−0.5', '误差为-0.5', '误差为 -0.5', '误差为 − 0.5', '（−0.5）', '(-0.5)'):
            with self.subTest(text=text):
                self.assertEqual(numeric_tokens(text), ['#dec:-0.5'])
        # 明确加号是同一个值，不能被当成负号，也不能被丢弃
        for text in ('+0.5', '(+0.5)', '误差为+0.5'):
            with self.subTest(text=text):
                self.assertEqual(numeric_tokens(text), ['#dec:0.5'])

    def test_line_start_bullet_is_not_a_negative_sign(self):
        # 行首 `- ` 是列表符号，不是负号；紧贴数字的 `-0.5` 才是负数
        self.assertEqual(numeric_tokens('- 8 GB 显存下'), ['#dec:8'])
        self.assertEqual(numeric_tokens('- 0.5 个百分点'), ['#pp:0.5'])
        self.assertEqual(numeric_tokens('-0.5'), ['#dec:-0.5'])
        self.assertEqual(numeric_tokens('  - 12 条记录'), ['#dec:12'])

    def test_connectors_still_excluded_after_sign_change(self):
        for text in ('0.5-0.7', 'A-1', '2026-10-24', '2026/10/24', '12:30', 'qwen2.5:1.5b', '1.5B', '2e-05',
                     '2026年11月16日', '11月16日恢复版', '3号'):
            with self.subTest(text=text):
                self.assertEqual(numeric_tokens(text), [])

    def test_chinese_ratio_field_key_is_reachable(self):
        for text in ('准确率 = 0.5067', '准确率=0.5067'):
            with self.subTest(text=text):
                self.assertEqual(numeric_tokens(text), ['#dec:0.5067', '#ratio:0.5067'])
        self.assertEqual(numeric_tokens('召回率 = 1'), ['#dec:1', '#ratio:1'])
        self.assertEqual(numeric_tokens('召回率 = 1.2'), ['#dec:1.2'])
        # 普通中文 key 不是比值指标，句中小数也不猜比值
        self.assertEqual(numeric_tokens('样本 = 0.5'), ['#dec:0.5'])
        self.assertEqual(numeric_tokens('该值约为 0.5'), ['#dec:0.5'])

    def test_precision_never_silently_merges(self):
        short_a = '0.12345678901234567890123456789012'
        short_b = '0.12345678901234567890123456789013'
        self.assertNotEqual(numeric_tokens(short_a), numeric_tokens(short_b))
        long_a = '0.' + '1' * 61 + '2'
        long_b = '0.' + '1' * 61 + '3'
        # 超出声明长度边界：不生成特征（宁可缺特征，也不做静默舍入合并）
        self.assertEqual(numeric_tokens(long_a), [])
        self.assertEqual(numeric_tokens(long_b), [])
        self.assertEqual(len(numeric_tokens('0.' + '1' * 32)[0]), len('#dec:0.') + 32)
        self.assertEqual(numeric_tokens('0.' + '1' * 33), [])

    def test_real_retrieval_counterexample_no_space_chinese_percent(self):
        doc = make_document('accuracy = 0.5067\ntest_n = 750', 'task2_pretrained.json', document_id='p-only')
        docs = [doc]
        self.assertEqual(search_evidence('准确率50.67%', docs, top_k=3)['candidates'], [])
        baseline = search_evidence('准确率 50.67%', docs, top_k=3)
        numeric = search_evidence('准确率50.67%', docs, top_k=3, numeric=True)
        self.assertEqual(baseline['candidates'], [])
        self.assertEqual(len(numeric['candidates']), 1)
        row = numeric['candidates'][0]
        self.assertEqual(row['document_id'], 'p-only')
        self.assertTrue(row['quote_verified'])
        self.assertEqual(doc['content'][row['start']:row['end']], row['text'])
        self.assertEqual(verify_quote(row, docs)['verified'], True)
        self.assertEqual(numeric['retrieval_mode'], 'numeric')


if __name__ == '__main__':
    unittest.main()
