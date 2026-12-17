import copy
import json
import tempfile
import unittest
from pathlib import Path

from sanad.engine import EvidenceEngine
from sanad.evaluate import evaluate, load_report


class ReportIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = EvidenceEngine()
        cls.report = evaluate(cls.engine, save=False)

    def verify(self, report):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'report.json'
            path.write_text(json.dumps(report))
            return load_report(self.engine, path)

    def test_current_report_accepted(self):
        self.assertEqual(self.verify(self.report)['dataset']['cases'], 48)

    def test_corpus_dataset_and_implementation_staleness_rejected(self):
        for field in ['corpus_fingerprint', 'implementation_fingerprint']:
            r = copy.deepcopy(self.report)
            r[field] = 'stale'
            with self.assertRaises(ValueError):
                self.verify(r)
        r = copy.deepcopy(self.report)
        r['dataset']['fingerprint'] = 'stale'
        with self.assertRaises(ValueError):
            self.verify(r)

    def test_review_probe_staleness_rejected(self):
        r = copy.deepcopy(self.report)
        r['challenge']['fingerprint'] = 'stale'
        with self.assertRaises(ValueError):
            self.verify(r)

    def test_corrupt_or_missing_metrics_rejected(self):
        for invalid in [None, [], {}, {'dataset':{}, 'results':[]}]:
            with self.assertRaises(ValueError):
                self.verify(invalid)
        r = copy.deepcopy(self.report)
        r['results'][0]['metrics']['recall_at_3'] = float('nan')
        with self.assertRaises(ValueError):
            self.verify(r)

    def test_impossible_rate_rejected(self):
        r = copy.deepcopy(self.report)
        r['results'][0]['metrics']['abstention_accuracy'] = 1.1
        with self.assertRaises(ValueError):
            self.verify(r)

    def test_missing_cases_rejected(self):
        r = copy.deepcopy(self.report)
        r['results'][0]['cases'].pop()
        with self.assertRaises(ValueError):
            self.verify(r)


if __name__ == '__main__':
    unittest.main()
