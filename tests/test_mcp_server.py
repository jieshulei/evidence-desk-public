"""MCP 参数、错误返回与真实 stdio 调用。"""
from io import BytesIO
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from dense_index import RetrievalUnavailable
from evidence_core import load_demo, make_document
from mcp_server import ROOT, EvidenceTools, Session, serve


def request(request_id, method, params=None):
    return {'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params or {}}


def initialize(version='2025-11-25'):
    return request(1, 'initialize', {'protocolVersion': version, 'capabilities': {},
                                     'clientInfo': {'name': 'test-client', 'version': '1'}})


def initialized():
    return {'jsonrpc': '2.0', 'method': 'notifications/initialized'}


def call(request_id, name, **arguments):
    return request(request_id, 'tools/call', {'name': name, 'arguments': arguments})


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.tools = EvidenceTools(load_demo(ROOT / 'data/demo_corpus.json'))
        self.session = Session(self.tools)
        self.session.handle(initialize())
        self.session.handle(initialized())

    def test_list_tools_matches_interface(self):
        result = self.session.handle(request(2, 'tools/list'))['result']
        self.assertEqual({tool['name'] for tool in result['tools']},
                         {'search_evidence', 'verify_quote', 'list_sources'})

    def test_search_defaults_to_baseline_and_carries_verified_candidates(self):
        result = self.session.handle(call(2, 'search_evidence', claim='青桐分类实验准确率达到95%'))['result']
        evidence = result['structuredContent']
        self.assertEqual(evidence['retrieval_mode'], 'baseline')
        self.assertTrue(evidence['candidates'])
        self.assertTrue(evidence['candidates'][0]['quote_verified'])

    def test_invalid_search_parameters_are_tool_errors(self):
        for args in ({}, {'claim': '  '}, {'claim': '字' * 2001}, {'claim': '文档', 'top_k': True},
                     {'claim': '文档', 'top_k': 0}, {'claim': '文档', 'mode': ['dense']},
                     {'claim': '文档', 'mode': 'unknown'}, {'claim': '文档', 'extra': 1}):
            with self.subTest(args=str(args)[:60]):
                result = self.session.handle(call(2, 'search_evidence', **args))['result']
                self.assertTrue(result['isError'])

    def test_quote_offsets_and_inexact_result(self):
        doc = make_document('条件：测试集😀准确率 75%。', '记录', '2', document_id='exact-quote')
        tools = EvidenceTools([doc])
        result = tools.call('verify_quote', {'doc_id': 'exact-quote', 'quote': '😀准确率 75%'})
        self.assertTrue(result['verified'])
        item = result['match']
        self.assertEqual(item['version'], '2')
        self.assertEqual(doc['content'][item['start']:item['end']], '😀准确率 75%')
        self.assertFalse(tools.call('verify_quote', {'doc_id': 'exact-quote', 'quote': '准确率 95%'})['verified'])

    def test_invalid_quote_and_unknown_document_are_tool_errors(self):
        for args in ({'doc_id': 'other', 'quote': '文字'}, {'doc_id': 'dev-classification', 'quote': ''}):
            with self.subTest(args=args):
                self.assertTrue(self.session.handle(call(2, 'verify_quote', **args))['result']['isError'])

    def test_dense_unavailable_is_explicit(self):
        with patch('mcp_server.SemanticSearch') as semantic:
            semantic.return_value.search.side_effect = RetrievalUnavailable('本机嵌入模型不可用')
            result = self.session.handle(call(2, 'search_evidence', claim='准确率', mode='dense'))['result']
        self.assertTrue(result['isError'])
        self.assertIn('不可用', result['content'][0]['text'])

    def test_unknown_tool_and_method_are_protocol_errors(self):
        self.assertEqual(self.session.handle(call(2, 'nope'))['error']['code'], -32602)
        self.assertEqual(self.session.handle(request(3, 'nope'))['error']['code'], -32601)

    def test_requires_lifecycle_handshake(self):
        new = Session(self.tools)
        self.assertEqual(new.handle(request(1, 'tools/list'))['error']['code'], -32002)
        self.assertEqual(new.handle(initialize('future-version'))['result']['protocolVersion'], '2025-11-25')
        self.assertEqual(new.handle(request(3, 'tools/list'))['error']['code'], -32002)
        self.assertIsNone(new.handle(initialized()))
        self.assertIn('tools', new.handle(request(4, 'tools/list'))['result'])

    def test_old_protocol_keeps_text_tool_response(self):
        new = Session(self.tools)
        self.assertEqual(new.handle(initialize('2024-11-05'))['result']['protocolVersion'], '2024-11-05')
        new.handle(initialized())
        result = new.handle(call(2, 'list_sources'))['result']
        self.assertNotIn('structuredContent', result)
        self.assertTrue(json.loads(result['content'][0]['text'])['sources'])

    def test_parse_error_and_invalid_id_do_not_end_stream(self):
        bad_id = json.dumps(request(True, 'ping')).encode()
        out = BytesIO()
        serve(BytesIO(b'not json\n' + bad_id + b'\n{"jsonrpc":"2.0","id":4,"method":"ping"}\n'),
              out, self.session)
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([replies[0]['error']['code'], replies[1]['error']['code']], [-32700, -32600])
        self.assertEqual(replies[2]['id'], 4)

    def test_real_stdio_discovery_and_read_only_tools(self):
        messages = [initialize(), initialized(), request(2, 'tools/list'),
                    call(3, 'list_sources'), call(4, 'search_evidence', claim='青桐分类实验准确率', top_k=1),
                    call(5, 'verify_quote', doc_id='dev-classification', quote='准确率 75%')]
        stdin = ''.join(json.dumps(message, ensure_ascii=False) + '\n' for message in messages)
        process = subprocess.run([sys.executable, '-B', str(ROOT / 'mcp_server.py')],
                                 input=stdin, capture_output=True, text=True, encoding='utf-8',
                                 timeout=15, check=True)
        self.assertEqual(process.stderr, '')
        events = [json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual([event['id'] for event in events], [1, 2, 3, 4, 5])
        self.assertEqual(events[2]['result']['structuredContent']['sources'][0]['id'], 'dev-classification')
        self.assertEqual(events[3]['result']['structuredContent']['candidates'][0]['document_id'],
                         'dev-classification')
        self.assertTrue(events[4]['result']['structuredContent']['verified'])
