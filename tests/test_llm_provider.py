"""云端接口用替身响应覆盖传输、引文及资料改版。"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from llm_provider import OpenAIChat
from server import ROOT, Workbench


class CloudModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {
            'EVIDENCE_LLM_PROVIDER': 'openai',
            'EVIDENCE_LLM_BASE_URL': 'https://api.example.test/v1/',
            'EVIDENCE_LLM_API_KEY': 'example-fixture',
            'EVIDENCE_LLM_MODEL': 'test-model',
        }
        with patch.dict(os.environ, env):
            self.state = Workbench(Path(self.tmp.name), ROOT / 'data/demo_corpus.json')
        self.claim = '青桐分类实验准确率达到 95%'

    def reply(self, payload, alter=None, finish='stop'):
        request_data = json.loads(payload.data)
        evidence = json.loads(request_data['messages'][-1]['content'])['evidence'][0]
        suggestion = {'verdict': 'does_not_support', 'analysis': '候选记录了受控实验的准确率。',
                      'followup': '', 'gaps': [],
                      'citations': [{'candidate_id': evidence['id'], 'quote': evidence['text'][:24]}]}
        if alter:
            alter(suggestion)
        return {'choices': [{'finish_reason': finish,
                             'message': {'content': json.dumps(suggestion, ensure_ascii=False)}}]}

    def analyze(self, audit=None, alter=None, finish='stop'):
        class Response:
            def __enter__(inner):
                return inner

            def __exit__(inner, *args):
                return False

            def read(inner, limit):
                return json.dumps(inner.raw).encode('utf-8')

        def transport(request, timeout):
            self.assertEqual(request.full_url, 'https://api.example.test/v1/chat/completions')
            self.assertEqual(request.get_header('Authorization'), 'Bearer example-fixture')
            payload = json.loads(request.data)
            self.assertEqual(payload['model'], 'test-model')
            self.assertEqual(payload['response_format']['type'], 'json_schema')
            self.assertTrue(payload['response_format']['json_schema']['strict'])
            response = Response()
            response.raw = self.reply(request, alter, finish)
            return response

        with patch.object(self.state.cloud.opener, 'open', side_effect=transport):
            return self.state.model_analysis(self.claim, audit=audit)

    def test_structured_advice_has_exact_document_offsets(self):
        audit = {}
        outcome = self.analyze(audit)
        self.assertTrue(outcome['available'])
        self.assertEqual(outcome['mode'], 'openai')
        self.assertEqual(outcome['verdict'], 'does_not_support')
        citation, = outcome['citations']
        document = next(d for d in self.state.documents if d['id'] == citation['document_id'])
        self.assertEqual(citation['quote'], document['content'][citation['start']:citation['end']])
        self.assertNotIn('example-fixture', repr(audit))
        self.assertEqual(self.state.retrieval_mode, 'baseline')

    def test_invented_candidate_id_is_rejected(self):
        outcome = self.analyze(alter=lambda c: c['citations'][0].update(candidate_id='unseen'))
        self.assertFalse(outcome['available'])

    def test_modified_quote_is_rejected(self):
        outcome = self.analyze(alter=lambda c: c['citations'][0].update(quote='伪造原文'))
        self.assertFalse(outcome['available'])

    def test_judgement_requires_citations(self):
        self.assertFalse(self.analyze(alter=lambda c: c.update(citations=[]))['available'])

    def test_truncated_response_is_rejected(self):
        self.assertFalse(self.analyze(finish='length')['available'])

    def test_material_update_during_request_discards_advice(self):
        def update(_):
            self.state.add_document('新材料', '发生换版。', version='2')

        outcome = self.analyze(alter=update)
        self.assertTrue(outcome['stale'])
        self.assertFalse(outcome['available'])
        self.assertFalse(self.state.model_generation_verified)

    def test_deepseek_json_mode_still_receives_schema(self):
        client = OpenAIChat('https://api.deepseek.com', 'example-fixture')
        message = {'role': 'system', 'content': '返回 JSON'}
        payload = client.payload('deepseek-test', [message, {'role': 'user', 'content': '{}'}], [{'id': 'p-1'}])
        self.assertEqual(payload['response_format'], {'type': 'json_object'})
        self.assertIn('"enum": ["p-1"]', payload['messages'][0]['content'])

    def test_nonlocal_cleartext_and_userinfo_are_rejected(self):
        for url in ('http://api.example.test/v1', 'https://user@localhost/v1'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                OpenAIChat(url, 'example-fixture')
