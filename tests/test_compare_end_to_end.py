import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch
from evidence_core import make_document, paragraphs
from compare_end_to_end import score, score_response, summary, validate_cases, coverage, redact, provider_failure, main

class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.docs = [make_document('X5｜模式 A｜时长 93 分钟\n\nX5｜模式 B｜时长 135 分钟', '来源')]
        self.rows = paragraphs(self.docs[0])
        self.sent = [{'id': r['id'], 'title': r['title'], 'text': r['text']} for r in self.rows]
        self.case = {'id':'a', 'expected_verdict':'supports', 'anchors':[
            {'document_id': self.rows[0]['document_id'], 'contains':'X5｜模式 A｜时长 93 分钟'},
            {'document_id': self.rows[1]['document_id'], 'contains':'X5｜模式 B｜时长 135 分钟'}]}
    def output(self, verdict='supports', citations=None):
        return {'verdict':verdict, 'analysis':'检查条件', 'gaps':[], 'followup':'',
                'citations': citations if citations is not None else [
                    {'candidate_id': r['id'], 'quote':r['text']} for r in self.rows]}
    def test_compound_requires_both_citations(self):
        content = self.output(citations=[{'candidate_id': self.rows[0]['id'], 'quote': self.rows[0]['text']}])
        result = score(self.case, content, self.sent, self.rows, self.docs)
        self.assertTrue(result['verdict_correct'])
        self.assertFalse(result['fully_correct'])
        self.assertEqual(result['citation_anchor_hits'], [True, False])
    def test_contradiction_is_incorrect_even_with_valid_quotes(self):
        result = score(self.case, self.output('does_not_support'), self.sent, self.rows, self.docs)
        self.assertEqual(result['status'], 'valid')
        self.assertFalse(result['verdict_correct'])
        self.assertTrue(result['citation_coverage'])
    def test_invented_quote_rejected_not_insufficient(self):
        content = self.output('insufficient', [{'candidate_id': self.rows[0]['id'], 'quote':'凭空捏造'}])
        self.assertEqual(score(self.case, content, self.sent, self.rows, self.docs)['status'], 'program_rejection')
    def test_not_sent_quote_rejected(self):
        content = self.output(citations=[{'candidate_id': self.rows[1]['id'], 'quote': self.rows[1]['text']}])
        self.assertEqual(score(self.case, content, self.sent[:1], self.rows[:1], self.docs)['status'], 'program_rejection')
    def test_insufficient_is_a_valid_class(self):
        case = {'expected_verdict':'insufficient', 'anchors':[]}
        result = score(case, self.output('insufficient', []), self.sent, self.rows, self.docs)
        self.assertTrue(result['fully_correct'])
        self.assertIsNone(result['citation_coverage'])
    def test_summary_uses_all_attempts_denominator(self):
        def record(status, verdict=None, expected='insufficient', anchors=0):
            return {'mode':'full','expected_anchor_count':anchors,'input_anchor_hits':[True]*anchors,
                    'expected_verdict':expected,'score':{'status':status,'verdict':verdict,
                    'verdict_correct':verdict == expected, 'fully_correct':verdict == expected}}
        rows = [record('valid','insufficient'),record('valid','does_not_support'),
                record('provider_failure'),record('program_rejection')]
        result = summary(rows)['full']
        self.assertEqual((result['attempted'],result['valid'],result['provider_failure'],result['program_rejection']), (4,2,1,1))
        self.assertEqual((result['accuracy_denominator'],result['verdict_correct'],result['insufficient_false_positive']), (4,1,1))
    def test_anchor_must_be_in_one_paragraph(self):
        case = dict(self.case, anchors=[{'document_id':self.rows[0]['document_id'], 'contains':'93 分钟X5'}])
        self.assertEqual(coverage(case['anchors'], self.rows), [False])
        with self.assertRaises(ValueError): validate_cases([case], self.docs)
    def test_secret_redaction_nested(self):
        self.assertEqual(redact({'a':['xsecretz']},'secret'), {'a':['x[REDACTED]z']})
    def test_truncated_response_is_rejection(self):
        raw = {'choices':[{'finish_reason':'length','message':{'content':'{}'}}]}
        self.assertEqual(score_response(self.case, raw, self.sent, self.rows, self.docs)['status'], 'program_rejection')
    def test_context_failure_does_not_expose_response(self):
        err = HTTPError('http://localhost', 400, 'secret', {},
                        io.BytesIO(b'request exceeds the available context size: secret'))
        self.assertEqual(provider_failure(err), {'provider_error':'HTTPError', 'http_status':400,
                                                 'failure_kind':'context_limit'})
    def test_medians_count_only_available_usage_and_latency(self):
        def record(status, latency, usage):
            return {'mode':'full', 'expected_anchor_count':0, 'input_anchor_hits':[],
                    'expected_verdict':'insufficient', 'score':{'status':status},
                    'latency_ms':latency, 'usage':usage}
        s = summary([record('valid',10,{'prompt_tokens':100}),
                     record('provider_failure',30,None), record('valid',20,{'prompt_tokens':300})])['full']
        self.assertEqual(s['latency_ms_all_attempts'], {'median':20, 'count':3})
        self.assertEqual(s['latency_ms_valid'], {'median':15, 'count':2})
        self.assertEqual(s['provider_tokens']['prompt_tokens'], {'median':200, 'count':2})
        self.assertEqual(s['provider_tokens']['completion_tokens'], {'median':None, 'count':0})
    def test_two_modes_and_replay_without_provider(self):
        content = self.output('insufficient', [])
        raw = {'choices':[{'finish_reason':'stop','message':{'content':json.dumps(content)}}],
               'usage':{'prompt_tokens':12, 'completion_tokens':4}}
        with tempfile.TemporaryDirectory() as tmp:
            original, replay = Path(tmp)/'run.json', Path(tmp)/'replay.json'
            with patch.object(sys, 'argv', ['compare', '--limit','1','--output',str(original)]), \
                 patch('llm_provider.OpenAIChat.request', return_value=raw) as request, \
                 contextlib.redirect_stdout(io.StringIO()):
                main()
            self.assertEqual(request.call_count, 2)
            for call in request.call_args_list:
                payload = call.args[0]
                data = json.loads(payload['messages'][1]['content'])
                self.assertEqual(payload['max_tokens'], 768)
                self.assertTrue(all(len(pair) == 2 and pair[0].startswith('p-') for pair in data['evidence']))
                enum = payload['response_format']['json_schema']['schema']['properties']['citations']['items']['properties']['candidate_id']['enum']
                self.assertEqual(enum, [pair[0] for pair in data['evidence']])
            with patch.object(sys, 'argv', ['compare', '--limit','1','--output',str(replay),'--replay',str(original)]), \
                 patch('llm_provider.OpenAIChat.request', side_effect=AssertionError('network used')), \
                 contextlib.redirect_stdout(io.StringIO()):
                main()
            a, b = (json.loads(p.read_text(encoding='utf-8')) for p in (original,replay))
            self.assertEqual(a['summary'], b['summary'])
            self.assertEqual([x['score'] for x in a['records']], [x['score'] for x in b['records']])

if __name__ == '__main__': unittest.main()
