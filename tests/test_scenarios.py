"""Check the separate 16-question diagnostic against the original handbook."""
import csv
import hashlib
import unittest
from collections import Counter

from sanad.engine import EvidenceEngine
from sanad.retrieval import ROOT

SCENARIOS = ROOT / 'data' / 'detail_scenarios.tsv'


class ScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with SCENARIOS.open(encoding='utf-8', newline='') as stream:
            cls.rows = list(csv.DictReader(stream, delimiter='\t'))
        cls.engine = EvidenceEngine()
        cls.documents = {doc['id']: doc for doc in cls.engine.index.documents}

    def test_original_questions_and_labels(self):
        self.assertEqual(hashlib.sha256(SCENARIOS.read_bytes()).hexdigest(),
                         '9d4503e1b011faf2b707cef3477350bf7c3c931b13f55b830aca83e65508fdb3')
        self.assertEqual(len({row['question'] for row in self.rows}), 16)
        counts = Counter((row['language'], row['expected_source'] != '-') for row in self.rows)
        self.assertEqual(counts, {(lang, supported): 4 for lang in ('ar', 'en') for supported in (True, False)})
        for row in self.rows:
            self.assertTrue(row['reason'].strip())
            if row['expected_source'] != '-':
                self.assertIn(row['expected_source'], self.documents)

    def test_exact_policy_or_abstention(self):
        for line, row in enumerate(self.rows, start=2):
            language = row['language']
            expected = row['expected_source']
            for k in (1, 3, 5):
                with self.subTest(line=line, language=language, expected=expected, k=k):
                    result = self.engine.query(row['question'], 'hybrid', top_k=k, generate=False)
                    self.assertEqual(result['trace']['query_language'], language)
                    self.assertFalse(result['generation']['attempted'])
                    self.assertFalse(result['generation']['used'])
                    citations = result['citations']
                    if expected == '-':
                        self.assertEqual(result['status'], 'abstained')
                        self.assertEqual(citations, [])
                        self.assertEqual(result['answer_kind'], 'none')
                        continue

                    self.assertEqual(result['status'], 'evidence_found')
                    self.assertEqual([source['id'] for source in citations], [expected])
                    source = self.documents[expected]
                    self.assertIn(citations[0]['rank'], range(1, k + 1))
                    for field in ('text', 'version', 'source_sha256'):
                        self.assertEqual(citations[0][field], source[field])
                    self.assertEqual(result['answer_kind'], 'extractive')
                    self.assertEqual(result['answer'], source['text_' + language])
