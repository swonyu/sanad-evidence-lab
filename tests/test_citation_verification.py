import hashlib
import json
import unittest
from unittest.mock import patch

from sanad.engine import select_quote
from sanad.retrieval import EvidenceIndex


class CitationVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = EvidenceIndex()
        cls.doc = cls.index.documents[0]

    def test_digest_is_canonical_source_identity(self):
        fields = ['id','title','title_ar','section','language','version','text','text_en','text_ar','synthetic']
        independent = json.dumps({key:self.doc[key] for key in fields},sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
        self.assertEqual(self.doc['source_sha256'],hashlib.sha256(independent).hexdigest())

    def test_valid_citation_verifies(self):
        result = self.index.verify_citation(self.doc['id'],self.doc['version'],self.doc['source_sha256'])
        self.assertTrue(result['verified'])
        self.assertEqual(result['scope'],'loaded_corpus_snapshot')

    def test_changed_and_unknown_citations_fail(self):
        for source,version,digest in [('UNKNOWN','demo-1.0','a'*64),(self.doc['id'],'other',self.doc['source_sha256']),(self.doc['id'],self.doc['version'],'a'*64)]:
            self.assertFalse(self.index.verify_citation(source,version,digest)['verified'])

    def test_malformed_citation_rejected(self):
        for digest in [None,'abc','g'*64]:
            with self.assertRaises(ValueError):
                self.index.verify_citation(self.doc['id'],self.doc['version'],digest)

    @patch('sanad.engine.local_json')
    def test_context_budget_stops_before_model_request(self, local):
        oversized = {**self.doc,'text_en':'x'*13000}
        with self.assertRaises(ValueError):
            select_quote('device',[oversized],'test')
        local.assert_not_called()


if __name__ == '__main__':
    unittest.main()
