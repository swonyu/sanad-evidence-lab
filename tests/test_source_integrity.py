import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sanad.engine import select_quote
from sanad.retrieval import ROOT, EvidenceIndex


class SourceIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads((ROOT/'data'/'corpus.json').read_text())
        cls.doc = cls.original['documents'][0]

    def load_mutated(self, mutate):
        data = copy.deepcopy(self.original)
        mutate(data)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'corpus.json'
            path.write_text(json.dumps(data))
            return EvidenceIndex(path)

    def test_changed_language_field_cannot_break_provenance(self):
        with self.assertRaises(ValueError):
            self.load_mutated(lambda d: d['documents'][0].update(text_en='Invented policy absent from cited source.'))

    def test_language_field_cannot_select_a_negation_stripping_substring(self):
        with self.assertRaises(ValueError):
            self.load_mutated(lambda d: d['documents'][0].update(text_en='share passwords in the report.'))

    def test_missing_or_wrong_source_fields_rejected(self):
        for key, value in [('id',''), ('id','../secret'), ('version',None), ('title',[]), ('text_ar',''), ('synthetic',False)]:
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                self.load_mutated(lambda d, key=key, value=value: d['documents'][0].update({key:value}))

    def test_duplicate_identifiers_rejected(self):
        with self.assertRaises(ValueError):
            self.load_mutated(lambda d: d['documents'].append(d['documents'][0]))

    def test_synthetic_metadata_required(self):
        with self.assertRaises(ValueError):
            self.load_mutated(lambda d: d.update(synthetic=False))

    @patch('sanad.engine.local_json')
    def test_english_negation_stripping_rejected(self, local):
        local.return_value = {'response':json.dumps({'supported':True,'document_id':'SEC-01','quote':'share passwords in the report.'})}
        with self.assertRaises(ValueError):
            select_quote('device passwords', [self.doc], 'test')

    @patch('sanad.engine.local_json')
    def test_arabic_negation_stripping_rejected(self, local):
        local.return_value = {'response':json.dumps({'supported':True,'document_id':'SEC-01','quote':'تشارك كلمات المرور في البلاغ.'})}
        with self.assertRaises(ValueError):
            select_quote('كلمات المرور', [self.doc], 'test')

    @patch('sanad.engine.local_json')
    def test_source_id_selection_returns_whole_paragraph(self, local):
        local.return_value = {'response':'{"supported":true,"document_id":"SEC-01"}'}
        quote, source = select_quote('lost device', [self.doc], 'test')
        self.assertEqual(quote, self.doc['text_en'])
        self.assertIn('Do not share passwords', quote)
        self.assertEqual(source, 'SEC-01')

    @patch('sanad.engine.local_json')
    def test_arabic_source_id_selection_returns_whole_paragraph(self, local):
        local.return_value = {'response':'{"supported":true,"document_id":"SEC-01"}'}
        quote, source = select_quote('فقدان الجهاز', [self.doc], 'test')
        self.assertEqual(quote, self.doc['text_ar'])
        self.assertIn('لا تشارك كلمات المرور', quote)


if __name__ == '__main__':
    unittest.main()
