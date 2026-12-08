import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dense_index import RetrievalUnavailable, SemanticSearch
from evidence_core import load_demo, verify_quote
from server import Workbench

CLAIM_ID = 'C1'


def _claims():
    return json.loads((ROOT / 'data/insta360_review_claims.json').read_text(encoding='utf-8'))['claims']


class Insta360SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = ROOT / 'data/insta360_corpus.json'
        cls.row_corpus = ROOT / 'data/insta360_corpus_row.json'
        cls.documents = load_demo(cls.corpus)
        cls.manifest = json.loads((ROOT / 'data/insta360_sources.json').read_text(encoding='utf-8'))['sources']
        cls.claims = _claims()

    def _state(self, corpus, mode='baseline'):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        return Workbench(Path(self.temp.name), corpus, retrieval_mode=mode)

    def test_every_source_keeps_url_chapter_and_capture_date(self):
        self.assertEqual([item['id'] for item in self.manifest], [doc['id'] for doc in self.documents])
        for item, doc in zip(self.manifest, self.documents):
            with self.subTest(source=item['id']):
                self.assertTrue(item['url'].startswith('https://onlinemanual.insta360.com/'))
                self.assertTrue(item['chapter'])
                self.assertRegex(item['retrieved_at'], r'^\d{4}-\d{2}-\d{2}$')
                self.assertEqual(doc['version'], item['retrieved_at'])
                self.assertEqual(doc['source_url'], item['url'])
                self.assertEqual(doc['node_path'], item['chapter'])

    def test_candidates_carry_official_source_and_stay_quote_verified(self):
        state = self._state(self.corpus)
        result = state.search('X5 拍摄的 8K 全景素材可以在手机 App 直接以 8K 导出')
        self.assertTrue(result['candidates'])
        for candidate in result['candidates']:
            with self.subTest(candidate=candidate['id']):
                self.assertTrue(candidate['quote_verified'])
                self.assertTrue(verify_quote(candidate, state.documents)['verified'])
                self.assertTrue(candidate['source_url'].startswith('https://onlinemanual.insta360.com/'))

    def test_counterexample_keeps_column_label_after_table_expansion(self):
        claim = next(item for item in self.claims if item['id'] == CLAIM_ID)
        evidence = next(item for item in claim['expected_evidence'] if item['document_id'] == 'app-hfr-limits')
        expanded = self._state(self.corpus).search(claim['claim'])
        hit = next((row for row in expanded['candidates']
                    if row['document_id'] == evidence['document_id'] and evidence['decisive'] in row['text']), None)
        self.assertIsNotNone(hit, '修复后决定性片段应进入候选')
        self.assertIn(evidence['context'], hit['text'])

    def test_row_conversion_is_what_loses_the_column_label(self):
        claim = next(item for item in self.claims if item['id'] == CLAIM_ID)
        evidence = next(item for item in claim['expected_evidence'] if item['document_id'] == 'app-hfr-limits')
        row_result = self._state(self.row_corpus).search(claim['claim'])
        hit = next((row for row in row_result['candidates']
                    if row['document_id'] == evidence['document_id'] and evidence['decisive'] in row['text']), None)
        self.assertIsNotNone(hit)
        self.assertNotIn(evidence['context'], hit['text'])

    def test_baseline_review_works_without_a_local_model(self):
        state = self._state(self.corpus)
        self.assertIsNone(state.semantic)
        result = state.search('X5 标配电池在 8K@30fps 下续航约 93 分钟')
        self.assertTrue(result['candidates'])
        self.assertEqual(result['retrieval_mode'], 'baseline')

    def test_dense_mode_reports_unavailable_when_the_model_is_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            search = SemanticSearch('http://127.0.0.1:1', Path(directory) / 'semantic')
            with self.assertRaises(RetrievalUnavailable):
                search.search(self.documents, 'revision', 'X5 8K 导出', 'dense', 5, 2, True)

    def test_old_citation_is_blocked_after_the_material_changes_version(self):
        state = self._state(self.corpus)
        claim = 'X5 标配电池在 8K@30fps 下续航约 93 分钟'
        result = state.search(claim)
        candidate = next(row for row in result['candidates'] if row['document_id'] == 'x5-battery-life')
        record = state.save_review(dict(claim=claim, decision='supports', candidate_ids=[candidate['id']],
                                        snapshot_id=result['snapshot_id']))
        self.assertEqual(record['candidate_snapshots'][0]['source_url'], candidate['source_url'])
        self.assertEqual(record['candidate_snapshots'][0]['version'], candidate['version'])
        for doc in state.documents:
            if doc['id'] == 'x5-battery-life':
                doc['content'] = doc['content'].replace('约 93 分钟', '约 95 分钟')
                doc['version'] = '2026-12-09'
        self.assertFalse(verify_quote(candidate, state.documents)['verified'])
        with self.assertRaises(ValueError) as caught:
            state.save_review(dict(claim=claim, decision='supports', candidate_ids=[candidate['id']],
                                   snapshot_id=result['snapshot_id']))
        self.assertIn('过期', str(caught.exception))
        self.assertEqual(len(state.records()), 1)


if __name__ == '__main__':
    unittest.main()
