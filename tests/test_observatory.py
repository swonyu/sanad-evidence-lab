"""Replay the frozen observatory questions and vary the facts in other settings."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from sanad.engine import EvidenceEngine
from sanad.retrieval import ROOT, EvidenceIndex


class ObservatoryTests(unittest.TestCase):
    def check_result(self, engine, question, lang, expected, k):
        result = engine.query(question, 'hybrid', top_k=k, generate=False)
        self.assertEqual(result['trace']['query_language'], lang)
        self.assertEqual(result['trace']['corpus_fingerprint'], engine.index.fingerprint)
        self.assertFalse(result['generation']['attempted'])
        self.assertFalse(result['generation']['used'])
        self.assertEqual([c['id'] for c in result['citations']], [expected['id']] if expected else [])
        if expected is None:
            self.assertEqual((result['status'], result['answer_kind']), ('abstained', 'none'))
            return
        self.assertEqual((result['status'], result['answer_kind']), ('evidence_found', 'extractive'))
        self.assertEqual(result['answer'], expected['text_' + lang])
        citation, = result['citations']
        self.assertEqual(citation['text'], expected['text'])
        self.assertTrue(engine.index.verify_citation(
            citation['id'], citation['version'], citation['source_sha256'])['verified'])

    def test_frozen_sources_and_questions(self):
        folder = ROOT / 'data' / 'observatory'
        book, cases = folder / 'book.json', folder / 'cases.json'
        engine = EvidenceEngine(EvidenceIndex(book))
        self.assertEqual(engine.index.fingerprint, '0228a01db44c0801b8f085f383be00b57a8a150e25e89762adeb2f5a54f0d18a')
        self.assertEqual(hashlib.sha256(cases.read_bytes()).hexdigest(),
                         'ed5e4bbd62946eb9a1f1f7c8b393cc6df4860c6afe7808e5a9db392306df2356')
        docs = {doc['id']: doc for doc in json.loads(book.read_bytes())['documents']}
        questions = json.loads(cases.read_bytes())
        self.assertEqual(len({row['q'] for row in questions}), 16)
        for row in questions:
            expected = docs[row['topic']] if row['expected'] else None
            self.assertEqual(row['expected'], [row['topic']] if expected else [])
            for k in (1, 3, 5):
                with self.subTest(k=k, question=row['q']):
                    self.check_result(engine, row['q'], row['lang'], expected, k)

    def check_change(self, question, heading, absent, stated):
        lang, other = ('ar', 'en') if '؟' in question else ('en', 'ar')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'book.json'
            for present, body in ((False, absent), (True, stated)):
                with self.subTest(question=question, present=present):
                    doc = dict(id='DEMO-1', section='Workshop', version='1', synthetic=True,
                               language='ar + en', title='Workshop', title_ar='الورشة')
                    doc['title_ar' if lang == 'ar' else 'title'] = heading
                    doc['text_' + lang] = body
                    # Keep the answer retrievable in the other field in both versions.
                    doc['text_' + other] = stated
                    doc['text'] = f"{doc['title']}\n{doc['text_en']}\n\n{doc['title_ar']}\n{doc['text_ar']}"
                    path.write_text(json.dumps(dict(name='Workshop', synthetic=True, documents=[doc])),
                                    encoding='utf-8')
                    engine = EvidenceEngine(EvidenceIndex(path))
                    self.assertTrue(engine.index.retrieve(question))
                    self.check_result(engine, question, lang, doc if present else None, 1)

    def test_dual_and_renewal(self):
        self.check_change('كم عدسة تصوير أقدر أستعير في المرة الواحدة؟', 'إعارة معدات التصوير',
                          'يجوز استعارة عدستين للقراءة. معدات التصوير للعرض فقط.',
                          'يجوز استعارة عدستين للتصوير.')
        self.check_change('هل أقدر أجدد استعارة معدات التصوير؟', 'إعارة معدات التصوير',
                          'يجب تجديد بطاقة الدخول قبل استعارة معدات التصوير.',
                          'يجوز تجديد استعارة معدات التصوير مرة واحدة.')

    def test_return_destination_and_responsibility(self):
        for distractor in ('Return the brushes in ten days.', 'Return the brushes to avoid a fee.',
                           'Return your key to the front desk.'):
            self.check_change('Where should I leave the brushes when I return them?', 'Paint brushes',
                              distractor, 'Return the brushes to the front desk.')
        self.check_change('Where do I leave the paint brushes?', 'Brush cleaning',
                          'Return the makeup brushes to reception.', 'Leave the paint brushes at reception.')
        self.check_change('Where should I leave the studio keys when I return them?', 'Studio keys',
                          'Return the keys by Friday.', 'Return the keys to the front desk.')
        self.check_change('Who collects the attendance sheets after class?', 'Attendance sheets',
                          'The coordinator collects pencils. After each class collect the attendance sheets. '
                          'Do not collect the attendance sheets early.',
                          'The instructor collects the attendance sheets after class.')

    def test_measurements_and_intervals(self):
        self.check_change('What size stencil do I need for the workshop?', 'Workshop stencil',
                          'Use a stencil on a panel measuring 50 by 60 cm.',
                          'Bring a stencil measuring 12 by 16 inches.')
        self.check_change('How often should I log the pressure during a test?', 'Pressure test',
                          'Log the pressure during the test. Record the speed in each five-minute interval.',
                          'Record the pressure for each five-minute interval during the test.')

    def test_return_place_belongs_to_the_requested_object(self):
        for distractor in ('Return the tools in a month.', 'Return the tools on the final date.',
                           'Return the tools in a clean condition.',
                           'Return the carving tools tomorrow. Return the gardening tools to reception.'):
            self.check_change('Where should I leave the carving tools when I return them?', 'Carving tools',
                              distractor, 'Leave the tools on the metal rack.')

    def test_instruction_owns_the_requested_value(self):
        for distractor in ('A sample panel measuring 10 by 15 inches is on display.',
                           'The store sells a replacement panel measuring 30 by 60 cm.'):
            self.check_change('What size panel do I need for the workshop?', 'Workshop panel',
                              'Bring a panel to the workshop. ' + distractor,
                              'Bring a wooden panel measuring 20 by 40 cm.')
        self.check_change('How often should I log the current during a test?', 'Current test',
                          'Log the current at the end and check the voltage every five minutes.',
                          'Log the current every five minutes and check the voltage at the end.')
