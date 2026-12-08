import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from server import Workbench, ollama_chat_url, presentation_identity

ROOT = Path(__file__).resolve().parents[1]


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        shutil.copyfile(ROOT / 'data/demo_corpus.json', self.data_dir / 'demo_corpus.json')
        self.state = Workbench(self.data_dir)

    def tearDown(self):
        self.temp.cleanup()

    def test_multipage_ids_and_roles(self):
        first = self.state.add_document('同一文件.pdf', '第一页模型测试结果。', page=1)
        second = self.state.add_document('同一文件.pdf', '第二页测试条件。', page=2)
        self.assertNotEqual(first['id'], second['id'])
        doc = self.state.add_document('只待核查', '紫水晶独有主张词', role='claim')
        result = self.state.search('紫水晶独有主张词')
        self.assertTrue(all(c['document_id'] != doc['id'] for c in result['candidates']))

    def test_explicit_presentation_corpus_and_examples_do_not_replace_default(self):
        corpus = self.data_dir / 'presentation.json'
        corpus.write_text(json.dumps([dict(id='real-source', title='历史结果', version='v1',
            role='evidence', source_family='fixture-classification', content='测试集360条，准确率0.856。')]), encoding='utf-8')
        examples = self.data_dir / 'examples.json'
        examples.write_text(json.dumps([dict(label='合成结果', claim='测试集准确率0.856',
            focus='核对样本数', suggested_revision='在360条测试集上准确率为0.856。')]), encoding='utf-8')
        state = Workbench(self.data_dir, corpus, examples)
        self.assertEqual([x['id'] for x in state.documents], ['real-source'])
        self.assertEqual(state.examples[0]['claim'], '测试集准确率0.856')
        self.assertTrue(state.search(state.examples[0]['claim'])['candidates'])
        self.assertEqual(len(self.state.documents), 7)

    def test_malformed_presentation_examples_rejected(self):
        examples = self.data_dir / 'invalid_examples.json'
        for value in ({'claim': '非列表'}, [{'claim': ''}], [{'claim': '模型', 'focus': []}]):
            with self.subTest(value=value):
                examples.write_text(json.dumps(value), encoding='utf-8')
                with self.assertRaises(ValueError):
                    Workbench(self.data_dir, examples_path=examples)

    def test_presentation_identity_binds_materials_and_record_directory(self):
        corpus = self.data_dir / 'demo_corpus.json'
        examples = self.data_dir / 'examples.json'
        examples.write_text('[{"claim":"模型结果"}]', encoding='utf-8')
        first = presentation_identity(self.data_dir, corpus, examples)
        self.assertEqual(first, presentation_identity(self.data_dir, corpus, examples))
        self.assertNotEqual(first, presentation_identity(self.data_dir / 'other', corpus, examples))
        examples.write_text('[{"claim":"修改后的模型结果"}]', encoding='utf-8')
        self.assertNotEqual(first, presentation_identity(self.data_dir, corpus, examples))

    def test_failed_batch_import_is_atomic(self):
        before = list(self.state.documents)
        with self.assertRaises(ValueError):
            self.state.add_documents([dict(title='第一页', content='模型测试。'), dict(title='第二页', content='')])
        self.assertEqual(self.state.documents, before)

    def test_manual_support_requires_current_evidence(self):
        claim = '模型测试准确率'
        result = self.state.search(claim)
        with self.assertRaises(ValueError):
            self.state.save_review(dict(claim=claim, decision='supports', candidate_ids=['forged'],
                                        snapshot_id=result['snapshot_id']))
        with self.assertRaises(ValueError):
            self.state.save_review(dict(claim=claim, decision='supports', candidate_ids=['forged']))
        self.assertFalse(self.state.records_path.exists())

    def test_records_preserve_source_and_human_author(self):
        claim = '模型准确率'
        result = self.state.search(claim)
        candidates = result['candidates']
        self.assertTrue(candidates)
        record = self.state.save_review(dict(claim=claim, decision='partial', candidate_ids=[candidates[0]['id']],
                                             snapshot_id=result['snapshot_id'], revised_claim='仅在本测试条件内。'))
        self.assertEqual(record['decision_by'], 'user')
        self.assertEqual(record['candidate_snapshots'][0]['document_hash'], candidates[0]['document_hash'])
        self.assertEqual(record['snapshot_id'], result['snapshot_id'])
        self.assertEqual(self.state.records()[0]['revised_claim'], '仅在本测试条件内。')

    def test_search_field_hints_follow_current_candidates_only(self):
        doc = self.state.add_document('字段材料.md',
                                      'val_best.v_accuracy = 0.842\ntest.test_accuracy = 0.856')
        self.state.add_document('无关材料.md', '完全无关的说明。')
        result = self.state.search('val_best.v_accuracy')
        ids = [candidate['id'] for candidate in result['candidates']]
        self.assertIn(doc['id'], [candidate['document_id'] for candidate in result['candidates']])
        self.assertTrue(result['field_hints'])
        self.assertLessEqual(set(result['field_hints']), set(ids))
        candidate = next(c for c in result['candidates'] if c['document_id'] == doc['id'])
        self.assertNotIn('field_hints', candidate)
        self.assertEqual([field['key'] for field in result['field_hints'][candidate['id']]['fields']],
                         ['val_best.v_accuracy', 'test.test_accuracy'])

    def test_field_hints_are_not_written_into_review_snapshots(self):
        self.state.add_document('字段材料.md', 'subset_size = 200\naccuracy.bert_finetuned = 0.91')
        result = self.state.search('accuracy.bert_finetuned')
        candidate = result['candidates'][0]
        record = self.state.save_review(dict(claim='accuracy.bert_finetuned', decision='partial',
                                             candidate_ids=[candidate['id']],
                                             snapshot_id=result['snapshot_id']))
        self.assertNotIn('field_hints', record['candidate_snapshots'][0])

    def test_model_unavailable_is_explicit(self):
        with patch('server.urllib.request.urlopen', side_effect=ConnectionError('offline')):
            result = self.state.model_analysis('模型准确率')
        self.assertFalse(result['available'])
        self.assertEqual(result['mode'], 'rules')
        self.assertNotIn('analysis', result)

    def test_model_cannot_invent_source_ids(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, *args):
                return json.dumps({'message': {'content': json.dumps({'analysis': '辅助判断', 'gaps': [], 'source_ids': ['invented']})}}).encode()
        with patch('server.urllib.request.urlopen', return_value=Response()):
            result = self.state.model_analysis('模型准确率')
        self.assertFalse(result['available'])
        self.assertEqual(result['error_type'], 'ValueError')

    def test_valid_model_transport_is_not_a_user_verdict(self):
        class Response:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, *args): return json.dumps(self.body).encode()
        def transport(req, **kwargs):
            payload = json.loads(req.data)
            allowed = payload['format']['properties']['source_ids']['items']['enum']
            self.assertTrue(allowed)
            content = dict(analysis='需核对材料范围。', gaps=[], followup='请核对测试条件。', source_ids=allowed[:1])
            return Response(dict(message=dict(content=json.dumps(content)), done=True, done_reason='stop'))
        with patch('server.urllib.request.urlopen', side_effect=transport):
            result = self.state.model_analysis('模型准确率')
        self.assertTrue(result['available'])
        self.assertTrue(self.state.model_generation_verified)
        self.assertIn('仍需人工核对', result['disclosure'])
        self.assertFalse(self.state.records_path.exists())

    def test_empty_or_truncated_model_output_is_not_accepted(self):
        class Response:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, *args): return json.dumps(self.body).encode()
        bodies = [dict(message=dict(content=json.dumps(dict(analysis=' ', gaps=[], followup='', source_ids=[]))), done_reason='stop'),
                  dict(message=dict(content='{"analysis":"cut off'), done_reason='length')]
        for body in bodies:
            with self.subTest(body=body), patch('server.urllib.request.urlopen', return_value=Response(body)):
                self.assertFalse(self.state.model_analysis('模型准确率')['available'])
                self.assertFalse(self.state.model_generation_verified)


class ModelEndpointGuardTests(unittest.TestCase):
    """EVIDENCE_OLLAMA_ENDPOINT 只允许本机回环地址。"""

    def test_loopback_endpoints_are_accepted(self):
        for value, expected in (
            ('http://127.0.0.1:11434', 'http://127.0.0.1:11434/api/chat'),
            ('http://localhost:11434/', 'http://localhost:11434/api/chat'),
            ('http://[::1]:11434', 'http://[::1]:11434/api/chat'),
            ('https://127.0.0.1:11434', 'https://127.0.0.1:11434/api/chat'),
        ):
            with self.subTest(value=value):
                self.assertEqual(ollama_chat_url(value), expected)

    def test_external_or_ambiguous_endpoints_are_rejected(self):
        for value in ('http://192.168.1.2:11434', 'http://example.com:11434',
                      'http://127.0.0.1.evil.com:11434', 'http://localhost.evil.com:11434',
                      'http://user@127.0.0.1:11434', 'ftp://127.0.0.1:11434',
                      'http://[::2]:11434', 'http://127.0.0.1:11434/?x=1',
                      'http://127.0.0.1:11434/#frag', 'http://127.0.0.1:bad'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ollama_chat_url(value)


class VersionConsistencyTests(unittest.TestCase):
    """资料版本与核对记录一致性：整份替换、快照校验、迟到响应。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        shutil.copyfile(ROOT / 'data/demo_corpus.json', self.data_dir / 'demo_corpus.json')
        self.state = Workbench(self.data_dir)

    def tearDown(self):
        self.temp.cleanup()

    def _pages(self, title, pages, role='evidence'):
        return [dict(title=title, content=text, page=index + 1, role=role) for index, text in enumerate(pages)]

    def test_same_name_multipage_replacement_drops_old_pages(self):
        group = 'upload:整份文件.txt'
        self.state.import_documents(self._pages('整份文件.txt', ['第一页 蓝鲸编号 A-1。', '第二页 红杉批次 B-2。']), group)
        self.assertTrue([c for c in self.state.search('红杉批次 B-2')['candidates']
                         if c['document_id'].startswith('user-')])
        result = self.state.import_documents(self._pages('整份文件.txt', ['第一页 蓝鲸编号 A-1 已更新。']), group)
        self.assertEqual(result['replaced'], 2)
        self.assertEqual(sorted(d['page'] for d in self.state.documents if d.get('import_group') == group), [1])
        leftovers = [c for c in self.state.search('红杉批次 B-2')['candidates'] if c['document_id'].startswith('user-')]
        self.assertEqual(leftovers, [])

    def test_role_change_removes_old_evidence_pages(self):
        group = 'upload:角色变更.txt'
        self.state.import_documents(self._pages('角色变更.txt', ['第一页 蓝鲸编号 A-1。', '第二页 红杉批次 B-2。']), group)
        self.state.import_documents(self._pages('角色变更.txt', ['同一份内容改作待核查材料。'], role='claim'), group)
        self.assertEqual([d for d in self.state.documents if d.get('import_group') == group and d['role'] == 'evidence'], [])
        self.assertEqual([c for c in self.state.search('红杉批次 B-2')['candidates']
                          if c['document_id'].startswith('user-')], [])

    def test_failed_replacement_keeps_old_documents(self):
        group = 'upload:失败导入.txt'
        self.state.import_documents(self._pages('失败导入.txt', ['第一页 蓝鲸编号 A-1。', '第二页 红杉批次 B-2。']), group)
        before = [dict(doc) for doc in self.state.documents]
        with self.assertRaises(ValueError):
            self.state.import_documents(self._pages('失败导入.txt', ['新版第一页。', '   ']), group)
        self.assertEqual(self.state.documents, before)

    def test_paste_document_stays_independent_from_upload_namespace(self):
        self.state.import_documents(self._pages('同名.txt', ['第一页 蓝鲸。', '第二页 红杉。']), 'upload:同名.txt')
        pasted = self.state.add_document('同名.txt', '粘贴的短句 银杏。')
        self.assertTrue(pasted['id'].startswith('paste-'))
        self.assertEqual(len([d for d in self.state.documents if d['title'] == '同名.txt']), 3)
        self.state.import_documents(self._pages('同名.txt', ['新版只有一页。']), 'upload:同名.txt')
        self.assertEqual(len([d for d in self.state.documents if d['id'].startswith('paste-')]), 1)

    def test_stale_snapshot_is_rejected_and_nothing_written(self):
        claim = '绿洲方案覆盖率 0.71'
        self.state.import_documents(self._pages('报告.txt', ['绿洲方案 覆盖率 0.71 结论。']), 'upload:报告.txt')
        result = self.state.search(claim)
        self.assertTrue(result['candidates'])
        chosen = result['candidates'][0]['id']
        self.state.import_documents(self._pages('报告.txt', ['绿洲方案改为 0.52。']), 'upload:报告.txt')
        with self.assertRaises(ValueError) as caught:
            self.state.save_review(dict(claim=claim, decision='does_not_support', candidate_ids=[chosen],
                                        snapshot_id=result['snapshot_id']))
        self.assertIn('过期', str(caught.exception))
        self.assertFalse(self.state.records_path.exists())

    def test_mixed_candidate_ids_are_rejected(self):
        claim = '模型准确率'
        result = self.state.search(claim)
        good = result['candidates'][0]['id']
        with self.assertRaises(ValueError) as caught:
            self.state.save_review(dict(claim=claim, decision='partial', candidate_ids=[good, 'p-not-in-result'],
                                        snapshot_id=result['snapshot_id']))
        self.assertIn('不在当前候选', str(caught.exception))
        self.assertFalse(self.state.records_path.exists())

    def test_snapshot_binds_retrieval_mode(self):
        numeric_state = Workbench(self.data_dir, retrieval_mode='numeric')
        baseline_snapshot = self.state.search('模型准确率')['snapshot_id']
        numeric_snapshot = numeric_state.search('模型准确率')['snapshot_id']
        self.assertNotEqual(baseline_snapshot, numeric_snapshot)
        with self.assertRaises(ValueError):
            self.state.save_review(dict(claim='模型准确率', decision='pending', candidate_ids=[],
                                        snapshot_id=numeric_snapshot))

    def test_zero_candidate_pending_review_still_saves(self):
        claim = 'zzzq placeholder token'
        result = self.state.search(claim)
        self.assertEqual(result['candidates'], [])
        record = self.state.save_review(dict(claim=claim, decision='pending', candidate_ids=[],
                                             snapshot_id=result['snapshot_id'], note='没有找到候选依据'))
        self.assertEqual(record['candidate_snapshots'], [])
        self.assertEqual(len(self.state.records()), 1)

    def test_stale_model_request_is_refused_without_calling_model(self):
        result = self.state.search('模型准确率')
        self.state.add_document('新资料.txt', '与主张无关的新材料。')
        with patch('server.urllib.request.urlopen', side_effect=AssertionError('模型不应被调用')):
            out = self.state.model_analysis('模型准确率', snapshot_id=result['snapshot_id'])
        self.assertFalse(out['available'])
        self.assertEqual(out['error_type'], 'StaleSnapshot')
        self.assertIn('snapshot_id', out)
        self.assertNotIn('analysis', out)

    def test_current_snapshot_model_call_carries_snapshot(self):
        result = self.state.search('模型准确率')
        class Response:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, *args): return json.dumps(self.body).encode()
        def transport(req, **kwargs):
            payload = json.loads(req.data)
            allowed = payload['format']['properties']['source_ids']['items']['enum']
            content = dict(analysis='需核对范围。', gaps=[], followup='', source_ids=allowed[:1])
            return Response(dict(message=dict(content=json.dumps(content)), done=True, done_reason='stop'))
        with patch('server.urllib.request.urlopen', side_effect=transport):
            out = self.state.model_analysis('模型准确率', snapshot_id=result['snapshot_id'])
        self.assertTrue(out['available'])
        self.assertEqual(out['snapshot_id'], result['snapshot_id'])

    def _valid_transport(self, on_request=None):
        class Response:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, *args): return json.dumps(self.body).encode()
        def transport(req, **kwargs):
            payload = json.loads(req.data)
            allowed = payload['format']['properties']['source_ids']['items']['enum']
            if on_request is not None:
                on_request(allowed)
            content = dict(analysis='需核对范围。', gaps=[], followup='', source_ids=allowed[:1])
            return Response(dict(message=dict(content=json.dumps(content)), done=True, done_reason='stop'))
        return transport

    def test_claim_whitespace_is_normalized_the_same_way_everywhere(self):
        """A2：前后空格/换行不得让“同一句主张”算出不同快照。"""
        padded = '  模型准确率\n'
        result = self.state.search(padded)
        self.assertEqual(result['claim'], '模型准确率')
        self.assertTrue(result['candidates'])
        with patch('server.urllib.request.urlopen', side_effect=self._valid_transport()):
            out = self.state.model_analysis(padded, snapshot_id=result['snapshot_id'])
        self.assertTrue(out['available'])
        record = self.state.save_review(dict(claim=padded, decision='partial',
                                             candidate_ids=[result['candidates'][0]['id']],
                                             snapshot_id=result['snapshot_id']))
        self.assertEqual(record['claim'], '模型准确率')
        # 实质改变仍必须拒绝旧快照
        with self.assertRaises(ValueError) as caught:
            self.state.save_review(dict(claim='  模型准确率更高\n', decision='pending', candidate_ids=[],
                                        snapshot_id=result['snapshot_id']))
        self.assertIn('过期', str(caught.exception))
        self.assertEqual(len(self.state.records()), 1)

    def test_retrieval_top_k_is_carried_into_analyze_and_save(self):
        """A3：分析与保存按本次检索实际 K 校验，不能固定回 5。"""
        claim = '模型准确率'
        one = self.state.search(claim, top_k=1)
        five = self.state.search(claim, top_k=5)
        self.assertEqual(one['top_k'], 1)
        self.assertNotEqual(one['snapshot_id'], five['snapshot_id'])
        with self.assertRaises(ValueError) as caught:
            self.state.save_review(dict(claim=claim, decision='pending', candidate_ids=[],
                                        snapshot_id=one['snapshot_id'], top_k=5))
        self.assertIn('过期', str(caught.exception))
        self.assertFalse(self.state.records_path.exists())
        with patch('server.urllib.request.urlopen', side_effect=AssertionError('不应调用模型')):
            stale = self.state.model_analysis(claim, snapshot_id=one['snapshot_id'], top_k=5)
        self.assertTrue(stale['stale'])
        record = self.state.save_review(dict(claim=claim, decision='partial',
                                             candidate_ids=[one['candidates'][0]['id']],
                                             snapshot_id=one['snapshot_id'], top_k=1))
        self.assertEqual(record['top_k'], 1)
        self.assertEqual(len(record['candidate_snapshots']), 1)
        for invalid in (0, 11, True, '1'):
            with self.subTest(top_k=invalid), self.assertRaises(ValueError):
                self.state.save_review(dict(claim=claim, decision='pending', candidate_ids=[],
                                            snapshot_id=one['snapshot_id'], top_k=invalid))

    def test_model_result_is_discarded_when_materials_change_during_call(self):
        """A1：模型调用期间另一标签页整份替换，返回可识别过期状态且不记成功。"""
        claim = '冲突材料 天狼星 编号 C-9'
        group = 'upload:冲突材料.md'
        self.state.import_documents([dict(title='冲突材料.md', content='天狼星 编号 C-9 覆盖率 0.71。', page=1)], group)
        result = self.state.search(claim)
        self.assertTrue(result['candidates'])
        def replace_then_answer(allowed):
            self.assertTrue(allowed)
            self.state.import_documents([dict(title='冲突材料.md', content='天狼星 编号 C-9 覆盖率改为 0.52。', page=1)], group)
        with patch('server.urllib.request.urlopen', side_effect=self._valid_transport(replace_then_answer)):
            out = self.state.model_analysis(claim, snapshot_id=result['snapshot_id'])
        self.assertFalse(out['available'])
        self.assertTrue(out['stale'])
        self.assertEqual(out['error_type'], 'StaleSnapshot')
        self.assertIn('模型分析期间', out['message'])
        self.assertNotIn('analysis', out)
        self.assertNotEqual(out['snapshot_id'], result['snapshot_id'])
        self.assertNotEqual(out['documents_revision'], result['documents_revision'])
        self.assertFalse(self.state.model_generation_verified)
        self.assertFalse(self.state.records_path.exists())

    def test_failed_model_call_still_reports_stale_when_materials_changed(self):
        claim = '模型准确率'
        result = self.state.search(claim)
        def replace_then_fail(*args, **kwargs):
            self.state.add_document('干扰材料.txt', '与主张无关的新材料。')
            raise ConnectionError('offline')
        with patch('server.urllib.request.urlopen', side_effect=replace_then_fail):
            out = self.state.model_analysis(claim, snapshot_id=result['snapshot_id'])
        self.assertTrue(out['stale'])
        self.assertEqual(out['error_type'], 'StaleSnapshot')


if __name__ == '__main__':
    unittest.main()
