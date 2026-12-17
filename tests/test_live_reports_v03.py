import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sanad.engine import EvidenceEngine
from sanad.evaluate import evaluate, load_report
from sanad.experiment_validation import fixture_snapshot
from sanad.retrieval import ROOT


class LiveReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine=EvidenceEngine()
        cls.report=evaluate(cls.engine,save=False)

    def validate(self, report):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'report.json'
            path.write_text(json.dumps(report))
            return load_report(self.engine,path)

    def test_altered_canonical_case_identity_and_expectations_rejected(self):
        for field,value in [('question','Fabricated'),('category','fabricated'),('language','ar'),('should_abstain',True),('expected_ids',['HR-01'])]:
            report=copy.deepcopy(self.report)
            report['results'][0]['cases'][0][field]=value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(report)

    def test_changed_summary_and_language_slice_rejected(self):
        for field,value in [('recall_at_3',.123),('mrr_at_3',.234),('passed',1),('p50_ms',-1),('recall_at_3',True)]:
            report=copy.deepcopy(self.report)
            report['results'][1]['metrics'][field]=value
            with self.subTest(field=field,value=value), self.assertRaises(ValueError):
                self.validate(report)
        report=copy.deepcopy(self.report)
        report['results'][0]['by_language']['ar']['cases']=200
        with self.assertRaises(ValueError):
            self.validate(report)

    def test_language_summary_boolean_and_float_counts_rejected(self):
        for key,value in [('cases',19.0),('recall_at_3',True)]:
            report=copy.deepcopy(self.report)
            report['results'][1]['by_language']['ar'][key]=value
            with self.assertRaises(ValueError):
                self.validate(report)
        report=copy.deepcopy(self.report)
        report['challenge']['results']=[None,None]
        with self.assertRaises(ValueError):
            self.validate(report)

    def test_probe_counter_metadata_and_support_claims_rejected(self):
        for field,value in [('unsupported_source_matches',0),('unsupported_cases',True)]:
            report=copy.deepcopy(self.report)
            report['challenge']['results'][0][field]=value
            with self.assertRaises(ValueError):
                self.validate(report)
        report=copy.deepcopy(self.report)
        report['challenge']['results'][0]['cases'][0]['support_assessment']='model_supported'
        with self.assertRaises(ValueError):
            self.validate(report)
        report=copy.deepcopy(self.report)
        report['challenge']['results'].pop()
        with self.assertRaises(ValueError):
            self.validate(report)

    def test_error_status_unknown_sources_and_false_passes_rejected(self):
        mutations=[{'status':'CRASHED','passed':True},{'retrieved_ids':['NONEXISTENT']},{'passed':False}]
        for changes in mutations:
            report=copy.deepcopy(self.report)
            report['results'][0]['cases'][0].update(changes)
            with self.assertRaises(ValueError):
                self.validate(report)

    def test_latency_extremes_and_boolean_metadata_rejected(self):
        for latency in [-1,float('inf'),float('nan'),True,10**400]:
            report=copy.deepcopy(self.report)
            report['results'][0]['cases'][0]['latency_ms']=latency
            with self.assertRaises(ValueError):
                self.validate(report)
        report=copy.deepcopy(self.report)
        report['dataset']['synthetic']=1
        with self.assertRaises(ValueError):
            self.validate(report)

    def test_read_cap_still_applies_if_stat_size_was_stale(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'report.json'
            path.write_bytes(b' '*5_000_001)
            real_stat=Path.stat
            class SmallStat:
                st_size=1
            def stale_stat(p,*args,**kwargs):
                return SmallStat() if p==path else real_stat(p,*args,**kwargs)
            with patch.object(Path,'stat',stale_stat),self.assertRaisesRegex(ValueError,'report limit'):
                load_report(self.engine,path)

    def test_invalid_engine_outcome_never_counts_as_abstention(self):
        expected=self.engine.query('device')
        for changes in [{'status':'CRASHED'},{'status':[]},{'trace':[]},{'support_assessment':'model_supported'},{'citations':[{'id':'UNKNOWN'}]},{'trace':{'latency_ms':10**400}}]:
            value={**expected,**changes}
            with patch.object(self.engine,'query',return_value=value),self.assertRaises(ValueError):
                evaluate(self.engine,save=False)

    def test_canonical_fixture_validation_precedes_engine_work(self):
        with patch('sanad.evaluate.fixture_snapshot',side_effect=ValueError('invalid labels')),patch.object(self.engine,'query') as query,self.assertRaises(ValueError):
            evaluate(self.engine,save=False)
        query.assert_not_called()

    def test_fixture_drift_during_query_preserves_prior_report(self):
        snapshot=fixture_snapshot(ROOT)
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'report.json'
            output.write_text('prior report')
            with patch('sanad.evaluate.REPORT',output),patch('sanad.evaluate.fixture_snapshot',return_value=snapshot),patch.object(type(snapshot),'assert_current',side_effect=ValueError('changed during run')),self.assertRaises(ValueError):
                evaluate(self.engine)
            self.assertEqual(output.read_text(),'prior report')

    def test_fixture_drift_during_save_preserves_prior_report(self):
        snapshot=fixture_snapshot(ROOT)
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'report.json'
            output.write_text('prior report')
            with patch('sanad.evaluate.REPORT',output),patch('sanad.evaluate.fixture_snapshot',return_value=snapshot),patch.object(type(snapshot),'assert_current',side_effect=[None,ValueError('changed during save')]),self.assertRaises(ValueError):
                evaluate(self.engine)
            self.assertEqual(output.read_text(),'prior report')
            self.assertEqual(list(Path(folder).iterdir()),[output])


if __name__=='__main__':
    unittest.main()
