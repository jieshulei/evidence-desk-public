import json
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from dense_index import RetrievalUnavailable
from server import ROOT, Workbench, handler_for


class BatchReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Workbench(Path(self.temp.name), ROOT / 'data/demo_corpus.json')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(self.state))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.revision = self.state.documents_revision()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.temp.cleanup()

    def post(self, path, data):
        request = Request(self.base + path, data=json.dumps(data).encode(),
                          headers={'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.load(error)

    def batch(self, **kwargs):
        return self.post('/api/batch-review', {'claims': ['模型准确率'],
                         'documents_revision': self.revision, **kwargs})

    def test_order_duplicates_search_equivalence_and_save(self):
        claims = [' 模型准确率 ', '不存在的词xyz', '模型准确率']
        status, result = self.batch(claims=claims, analyze=False, top_k=1)
        self.assertEqual(status, 200)
        self.assertEqual(result['documents_revision'], self.revision)
        rows = result['rows']
        self.assertEqual([r['claim'] for r in rows], ['模型准确率', claims[1], '模型准确率'])
        self.assertEqual(rows[0]['snapshot_id'], rows[2]['snapshot_id'])
        for row in rows:
            expected = self.state.search(row['claim'], 1)
            self.assertEqual({k: v for k, v in row.items() if k != 'analysis'}, expected)
            self.assertIsNone(row['analysis'])
        self.assertFalse(self.state.records_path.exists())
        status, saved = self.post('/api/reviews', {'claim': rows[0]['claim'], 'decision': 'pending',
                                  'candidate_ids': [], 'snapshot_id': rows[0]['snapshot_id'], 'top_k': 1})
        self.assertEqual(status, 201)
        self.assertEqual(saved['snapshot_id'], rows[0]['snapshot_id'])

    def test_model_failure_is_per_row_and_does_not_write_reviews(self):
        # Stub only the model request; the HTTP requests to the local test server remain real.
        with patch('server.urllib.request.urlopen', side_effect=URLError('offline')):
            # Calling the workbench directly avoids patching this test's HTTP client as well.
            result = self.state.batch_review(['模型准确率', '模型准确率'], True, self.revision)
        self.assertEqual(len(result['rows']), 2)
        for row in result['rows']:
            self.assertFalse(row['analysis']['available'])
            self.assertEqual(row['analysis']['mode'], 'rules')
            self.assertTrue(row['analysis']['hints'])
            self.assertEqual(row['analysis']['snapshot_id'], row['snapshot_id'])
        self.assertFalse(self.state.records_path.exists())

    def test_model_success_is_bound_to_returned_candidates(self):
        response = {'message': {'content': json.dumps({'analysis': '请核对准确率的范围。',
                    'gaps': ['缺少条件'], 'followup': '请核对数据集', 'source_ids': []})}, 'done': True}
        with patch('server.urllib.request.urlopen', return_value=BytesIO(json.dumps(response).encode())):
            result = self.state.batch_review(['模型准确率'], True, self.revision)
        row = result['rows'][0]
        self.assertTrue(row['analysis']['available'])
        self.assertEqual(row['analysis']['snapshot_id'], row['snapshot_id'])
        self.assertEqual(row['analysis']['documents_revision'], self.revision)
        self.assertIn('人工核对', row['analysis']['disclosure'])
        self.assertFalse(self.state.records_path.exists())

    def test_invalid_inputs_rejected_without_processing(self):
        invalid = [dict(claims=[]), dict(claims=['x'] * 21), dict(claims=[' ']),
                   dict(claims=['x' * 2001]), dict(claims=[1]), dict(analyze=1),
                   dict(top_k=True), dict(top_k=0), dict(documents_revision=None)]
        with patch.object(self.state, 'search', wraps=self.state.search) as search:
            for data in invalid:
                with self.subTest(data=data):
                    self.assertEqual(self.batch(**data)[0], 400)
            search.assert_not_called()

    def test_stale_before_start_and_between_rows(self):
        self.assertEqual(self.batch(documents_revision='old', analyze=False)[0], 409)
        search = self.state.search
        calls = 0

        def mutate_after_search(*args, **kwargs):
            nonlocal calls
            result = search(*args, **kwargs)
            calls += 1
            if calls == 1:
                self.state.add_document('变化', '模型准确率发生变化')
            return result

        with patch.object(self.state, 'search', side_effect=mutate_after_search):
            status, result = self.batch(claims=['模型准确率', '模型'], analyze=False)
        self.assertEqual(status, 409)
        self.assertNotIn('rows', result)
        self.assertFalse(self.state.records_path.exists())

    def test_change_during_model_io_is_rejected_and_lock_is_free(self):
        started, release = threading.Event(), threading.Event()
        result = []

        def slow_model(claim, snapshot_id, top_k):
            started.set()
            self.assertTrue(release.wait(4))
            return {'available': False, 'mode': 'rules', 'snapshot_id': snapshot_id,
                    'documents_revision': self.revision}

        with patch.object(self.state, 'model_analysis', side_effect=slow_model):
            thread = threading.Thread(target=lambda: result.append(self.batch()))
            thread.start()
            self.assertTrue(started.wait(3))
            self.state.add_document('并发变化', '模型准确率变化')
            release.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result[0][0], 409)
        self.assertNotIn('rows', result[0][1])

    def test_retrieval_failure_remains_explicit(self):
        with patch.object(self.state, 'search', side_effect=RetrievalUnavailable('检索不可用')):
            status, result = self.batch(analyze=False)
        self.assertEqual(status, 503)
        self.assertIn('检索不可用', result['error'])


if __name__ == '__main__':
    unittest.main()
