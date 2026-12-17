import json
import math
import random
import tempfile
import unittest
from pathlib import Path

from sanad.engine import EvidenceEngine
from sanad.retrieval import BM25, ROOT, EvidenceIndex


class MetamorphicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = EvidenceIndex()
        cls.engine = EvidenceEngine(cls.index)

    def test_arabic_diacritics_tatweel_invariant(self):
        variants = ['فقدان الجهاز','فَقْدَان الجِهَاز','فـقـدان الـجـهـاز']
        ranks = [[d['id'] for d in self.index.retrieve(q)] for q in variants]
        self.assertTrue(all(r == ranks[0] for r in ranks))

    def test_case_and_compatibility_width_invariant(self):
        a = [d['id'] for d in self.index.retrieve('lost device')]
        for query in ['LOST DEVICE','ｌｏｓｔ ｄｅｖｉｃｅ','... lost, device?!']:
            self.assertEqual(a,[d['id'] for d in self.index.retrieve(query)])

    def test_bm25_duplicate_query_terms_do_not_game_score(self):
        model = BM25(['lost device','device account','shipments'])
        self.assertEqual(model.score('device'),model.score('device device device'))

    def test_corpus_order_is_not_an_implicit_tiebreak(self):
        corpus = json.loads((ROOT/'data'/'corpus.json').read_text())
        random.Random(404).shuffle(corpus['documents'])
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'corpus.json'
            path.write_text(json.dumps(corpus))
            shuffled=EvidenceIndex(path)
            for question in ['approval','device','موافقة','company','expense receipt']:
                for algorithm in ['bm25','hybrid']:
                    self.assertEqual([d['id'] for d in self.index.retrieve(question,algorithm,5)],[d['id'] for d in shuffled.retrieve(question,algorithm,5)])

    def test_unknown_noise_cannot_increase_lexical_coverage(self):
        clean=self.engine.query('lost device')
        noisy=self.engine.query('lost device zzzqxxy zzzqxxz zzzqxyz')
        self.assertLessEqual(noisy['trace']['coverage_ratio'],clean['trace']['coverage_ratio'])

    def test_arabic_digits_do_not_change_english_question_language(self):
        self.assertEqual(self.engine.query('What is the hotel limit ٥٥٠?')['trace']['query_language'],'en')

    def test_unpaired_unicode_surrogate_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.query('device\ud800')

    def test_bounded_random_unicode_queries_do_not_crash(self):
        rng=random.Random(20261110)
        alphabet='abcXYZ0123 إجازةفقدانالجهازـَُِ!?.<>/&\n\t😀漢字'
        for _ in range(120):
            question=''.join(rng.choice(alphabet) for _ in range(rng.randint(1,80))).strip() or '?'
            result=self.engine.query(question)
            self.assertIn(result['status'],{'evidence_found','abstained','blocked'})
            self.assertTrue(math.isfinite(result['trace']['latency_ms']))
            self.assertTrue(0 <= result['trace']['coverage_ratio'] <= 1)
            if result['status']=='evidence_found':
                self.assertIn(result['answer'],result['citations'][0]['text'])


if __name__=='__main__':
    unittest.main()
