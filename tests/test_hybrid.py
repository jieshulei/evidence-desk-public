from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from dense_index import DIMENSIONS, DenseIndex, Embeddings, RetrievalUnavailable, clean_rewrites, fuse
from evidence_core import make_document, verify_quote
from server import Workbench

class TestHybrid(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)
        self.digest='a'*64
        self.embed_calls=[]
        self.batches=[]

    def embed(self,model,texts):
        self.embed_calls.extend(texts)
        return [(1.0,)+(0.0,)*(DIMENSIONS-1) for _ in texts], len(texts)*3

    def fixture(self,mode='baseline',expand=False):
        with patch('server.ROOT',self.path):
            corpus=self.path/'corpus.json'
            corpus.write_text('[]',encoding='utf-8')
            return Workbench(self.path,corpus,retrieval_mode=mode,query_expansion=expand)

    def test_rrf_missing_duplicate_and_stable_ties(self):
        a,b,c=({'id':x} for x in 'abc')
        scores=fuse([[b,b,c],[a]])
        self.assertEqual([x['id'] for x in scores],list('abc'))
        self.assertEqual(scores[0]['rrf_score'],scores[1]['rrf_score'])
        self.assertAlmostEqual(scores[2]['rrf_score'],1/63)

    def test_rewrite_number_validation(self):
        accepted,rejected=clean_rewrites('准确率为 84.2%',[
            'accuracy 为 84.2％','准确率 84.3%','准确率是多少'])
        self.assertEqual(accepted,['accuracy 为 84.2％'])
        self.assertEqual([x['reason'] for x in rejected],['new_number','missing_number'])

    def test_cache_identity_role_and_exact_quote(self):
        cache=Embeddings(self,self.path)
        a=make_document('可核实原文','材料','1',document_id='same')
        claim=make_document('绝不入库','草稿',role='claim')
        args=(cache,'embedding',self.digest)
        for _ in range(2):
            index=DenseIndex([a,claim],*args)
            rows=index.search('原文')['candidates']
            self.assertEqual(len(rows),1)
            self.assertTrue(verify_quote(rows[0],[a,claim])['verified'])
        self.assertEqual(self.embed_calls,['可核实原文','原文'])
        self.assertEqual(DenseIndex([dict(a,role='claim')],*args).rows,[])
        DenseIndex([dict(a,version='2')],*args)
        DenseIndex([dict(a,content='变更后的可核实原文')],*args)
        self.assertEqual(len(self.embed_calls),4)
        self.assertNotIn('绝不入库',self.embed_calls)

    def test_offline_modes_and_claim_exclusion(self):
        for mode in ('baseline','numeric','dense','hybrid-base','hybrid'):
            work=self.fixture(mode)
            work.documents=[make_document('词项仅在草稿','草稿',role='claim'),
                            make_document('词项另有依据','原文')]
            if mode in ('baseline','numeric'):
                with patch('dense_index.Ollama.request',side_effect=AssertionError('network')):
                    result=work.search('词项')
                    self.assertEqual([c['title'] for c in result['candidates']],['原文'])
            else:
                with patch.object(work.semantic.ollama,'tags',side_effect=RetrievalUnavailable('offline')):
                    with self.assertRaises(RetrievalUnavailable):
                        work.search('词项')
                with patch.object(work.semantic.ollama,'tags',return_value={work.semantic.model:self.digest}), \
                     patch.object(work.semantic.ollama,'embed',side_effect=self.embed):
                    self.assertEqual([r['title'] for r in work.search('词项')['candidates']],['原文'])

    def test_snapshot_records_identity_and_pins_unavailable_rewrite(self):
        work=self.fixture('hybrid',True)
        work.documents=[make_document('原文准确率', '证据')]
        client=work.semantic.ollama
        tags={work.semantic.model:self.digest,work.model:'b'*64}
        data={'claim':'准确率','decision':'pending','top_k':5}
        with patch.object(client,'tags',return_value=tags),patch.object(client,'embed',side_effect=self.embed), \
             patch.object(client,'rewrite',side_effect=[RetrievalUnavailable('offline'),
                     {'state':'applied','queries':['正确率','accuracy'],'rejected':[]}]) as rewrite:
            first=work.search('准确率')
            self.assertEqual(first['query_expansion']['state'],'unavailable')
            saved=work.save_review(dict(data,snapshot_id=first['snapshot_id']))
            self.assertEqual(saved['embedding']['digest'],self.digest)
            self.assertEqual(saved['retrieval_mode'],'hybrid')
            self.assertEqual(saved['query_expansion']['state'],'unavailable')
            second=work.search('准确率')
            self.assertNotEqual(first['snapshot_id'],second['snapshot_id'])
            self.assertEqual(work.search('准确率')['snapshot_id'],second['snapshot_id'])
            self.assertEqual(rewrite.call_count,2)
            tags[work.semantic.model]='c'*64
            self.assertNotEqual(work.search('准确率')['snapshot_id'],second['snapshot_id'])
