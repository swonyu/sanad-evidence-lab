"""Model-free regressions on two more synthetic corpora and paired evidence changes."""
import csv
import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from sanad.engine import EvidenceEngine
from sanad.retrieval import ROOT, EvidenceIndex

# Preserve the exact inputs used for the first run, including the label reasons.
HASHES = {
    'museum': ('2ad7c6040c2784778639f94cbc3820901defa6531d3509ed0deb5523d5b4ab23',
               '49a7c58059133a19c991d744c180b6fe3fec93d2894852e33899425e5cbabf16'),
    'radio': ('556d601a3f09ea513264d186a76571b8840916539651bfb3659a3818b16d34e5',
              '388580f43d0fce9217b5378103a9e53faffa764c304d706ae7a64e465d93f46e'),
}


class TransferTests(unittest.TestCase):
    def check_answer(self, engine, question, language, expected, k):
        result = engine.query(question, 'hybrid', top_k=k, generate=False)
        trace = result['trace']
        self.assertEqual(trace['query_language'], language)
        self.assertEqual(trace['corpus_fingerprint'], engine.index.fingerprint)
        self.assertFalse(result['generation']['attempted'])
        self.assertFalse(result['generation']['used'])
        self.assertEqual([c['id'] for c in result['citations']], [expected['id']] if expected else [])
        if not expected:
            self.assertEqual((result['status'], result['answer_kind']), ('abstained', 'none'))
            return
        self.assertEqual((result['status'], result['answer_kind']), ('evidence_found', 'extractive'))
        self.assertEqual(result['answer'], expected['text_' + language])
        citation, = result['citations']
        for key in ('text', 'version', 'title', 'title_ar'):
            self.assertEqual(citation[key], expected[key])
        self.assertTrue(engine.index.verify_citation(
            citation['id'], citation['version'], citation['source_sha256'])['verified'])
        self.assertIn(citation['rank'], range(1, k + 1))
        hit = engine.index.retrieve(trace['ranking_query'], top_k=k)[citation['rank'] - 1]
        self.assertEqual(citation, {key: hit[key] for key in citation})

    def test_frozen_questions_and_exact_sources(self):
        for name, (source_hash, question_hash) in HASHES.items():
            folder = ROOT / 'data' / name
            source = folder / 'corpus.json'
            questions = folder / 'questions.tsv'
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), source_hash)
            self.assertEqual(hashlib.sha256(questions.read_bytes()).hexdigest(), question_hash)
            docs = {d['id']: d for d in json.loads(source.read_bytes())['documents']}
            engine = EvidenceEngine(EvidenceIndex(source))
            self.assertEqual(engine.index.fingerprint, source_hash)
            with questions.open(encoding='utf-8', newline='') as stream:
                cases = list(csv.DictReader(stream, delimiter='\t'))
            self.assertEqual(len({case['question'] for case in cases}), 32)
            for language in ('ar', 'en'):
                ids = Counter(c['expected_source'] for c in cases if c['language'] == language)
                self.assertEqual(ids, Counter([*docs, *['-'] * 8]))
            for case in cases:
                label = case['expected_source']
                expected = None if label == '-' else docs[label]
                for k in (1, 3, 5):
                    with self.subTest(corpus=name, k=k, question=case['question']):
                        self.check_answer(engine, case['question'], case['language'], expected, k)

    def check_change(self, question, title, distractor, fact):
        """Keep the opposite-language field populated even after removing the evidence."""
        lang, other = ('ar', 'en') if '؟' in question else ('en', 'ar')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.json'
            for supplied in (True, False):
                doc = dict(id='LAB-91', version='demo', section='Operations', language='ar + en',
                           synthetic=True, title='Machine shop', title_ar='ورشة التصنيع')
                doc['title_ar' if lang == 'ar' else 'title'] = title
                doc['text_' + lang] = distractor + (' ' + fact if supplied else '')
                doc['text_' + other] = fact
                doc['text'] = f"{doc['title']}\n{doc['text_en']}\n\n{doc['title_ar']}\n{doc['text_ar']}"
                path.write_text(json.dumps(dict(name='Workshop', synthetic=True, documents=[doc])),
                                encoding='utf-8')
                engine = EvidenceEngine(EvidenceIndex(path))
                with self.subTest(question=question, supplied=supplied):
                    self.assertTrue(engine.index.retrieve(question))
                    self.check_answer(engine, question, lang, doc if supplied else None, 1)

    def test_counted_items_and_actions(self):
        self.check_change('How many clamps does the assembly kit contain?', 'Assembly kit',
                          'The assembly kit contains 12 brackets and a manual.',
                          'The assembly kit contains four clamps.')
        self.check_change('How many designs will the workshop publish each month?', 'Workshop designs',
                          'The workshop accepts five designs each month.',
                          'The workshop publishes two designs each month.')
        self.check_change('كم قطعة يجهز العامل في وردية الصباح؟', 'وردية الصباح',
                          'يجهز العامل الآلة قبل وردية الصباح بعشر دقائق.',
                          'يجهز العامل قطعتين في وردية الصباح.')
        self.check_change('وش نوع الحساسات في صندوق القياس وكم عددها؟', 'صندوق القياس',
                          'في صندوق القياس ثلاثة أسلاك.', 'يضم صندوق القياس حساسين حراريين.')

    def test_count_period_and_referent(self):
        self.check_change('How many prototypes can the studio produce per day?', 'Studio prototypes',
                          'The studio produces six prototypes per week.',
                          'The studio produces two prototypes per day.')
        self.check_change('كم قطعة ينتج المصنع كل شهر؟', 'إنتاج المصنع',
                          'ينتج المصنع قطعتين كل يوم.', 'ينتج المصنع ٦٠ قطعة كل شهر.')
        self.check_change('How many brackets does the workbench hold?', 'Workbench brackets',
                          'The workbench holds two screws under brackets.',
                          'The workbench holds six brackets.')

    def test_dimensions_and_plural_forms(self):
        self.check_change('What is the width in meters of the south door?', 'South door',
                          'The south door is 3 meters tall.', 'The south door is 2 meters wide.')
        self.check_change('كم عرض باب المخزن بالمتر؟', 'باب المخزن',
                          'يبلغ ارتفاع باب المخزن ٣ أمتار.', 'يبلغ عرض باب المخزن ٢ متر.')
        self.check_change('كم سيف في صندوق التدريب؟', 'صندوق التدريب',
                          'يضم صندوق التدريب ثلاثة أغطية.', 'يضم صندوق التدريب ثلاثة أسياف.')
        self.check_change('كم نسخة تتسع لها حافظة الملفات؟', 'حافظة الملفات',
                          'تتسع حافظة الملفات لقلمين.', 'تتسع حافظة الملفات لنسختين.')

    def test_responsibility_and_collection(self):
        self.check_change('Who reviews the workshop plans?', 'Workshop plans',
                          'The clerk prepares workshop plans for review.',
                          'The engineer reviews the workshop plans.')
        self.check_change('When can customers collect their finished cabinets?', 'Finished cabinets',
                          'Customers receive a notice at noon about finished cabinets. Collection is at the door.',
                          'Customers can collect their finished cabinets at noon.')
        self.check_change('متى يستلم الطلاب مشاريع التخرج؟', 'مشاريع التخرج',
                          'تصل رسالة للطلاب ظهر الأحد عن مشاريع التخرج. الاستلام في قاعة المعرض.',
                          'يستلم الطلاب مشاريع التخرج ظهر الاثنين.')

    def test_assignments_and_methods_need_evidence(self):
        self.check_change('Who deletes laboratory records?', 'Laboratory records',
                          'Delete laboratory records after 30 days.',
                          'The archivist deletes laboratory records.')
        self.check_change('Who prints library cards?', 'Library cards',
                          'Readers must carry library cards.', 'The clerk prints library cards.')
        self.check_change('مين يبلغ المتدرب بتغيير الموعد؟', 'تغيير الموعد',
                          'يحق للمتدرب طلب تغيير الموعد.', 'يبلغ المشرف المتدرب بتغيير الموعد.')
        self.check_change('من يصعد طلب الصيانة؟', 'طلب الصيانة',
                          'يستلم المكتب طلب الصيانة.', 'يصعد مدير الورشة طلب الصيانة.')
        self.check_change('Can I sign the studio agreement online?', 'Studio agreement',
                          'A signed studio agreement is required.', 'You may sign the studio agreement online.')
        self.check_change('هل يمكن توقيع اتفاقية التدريب اونلاين؟', 'اتفاقية التدريب',
                          'يتطلب التدريب اتفاقية موقعة.', 'يمكن توقيع اتفاقية التدريب إلكترونيًا.')
        self.check_change('When will the water filter be replaced?', 'Water filter',
                          'Inspect the water filter within two days.',
                          'The water filter is replaced every 30 days.')

    @patch('sanad.engine.model_status')
    @patch('sanad.engine.select_quote')
    def test_readiness_notice_for_source_matches(self, select_quote, model_status):
        engine = EvidenceEngine()
        for question, detail in (
            ('متى يجهز حساب الموظف الجديد؟', 'لجاهزية الحساب'),
            ('متى يصير حساب الموظف الجديد جاهز؟', 'لجاهزية الحساب'),
            ('When is the new joiner account prepared?', 'account to be ready'),
            ('When will the account for a new joiner be available?', 'account to be ready'),
        ):
            for method in ('hybrid', 'bm25'):
                with self.subTest(question=question, method=method):
                    result = engine.query(question, method, generate=False)
                    self.assertEqual(result['status'], 'evidence_found')
                    self.assertEqual(result['answer_kind'], 'extractive')
                    self.assertIn(detail, result['timing_notice'])
                    self.assertIn('readiness_time_unclear', result['trace']['guardrails'])
                    self.assertFalse(result['generation']['attempted'])
                    self.assertFalse(result['generation']['used'])
                    self.assertEqual(result['citations'][0]['id'], 'HR-03')
        select_quote.assert_not_called()
        model_status.assert_not_called()

    @patch('sanad.engine.model_status', return_value={'available': True, 'model': 'test-local'})
    @patch('sanad.engine.local_json')
    def test_selector_cannot_override_missing_timing(self, transport, _status):
        engine = EvidenceEngine()
        for question in ('متى يجهز حساب الموظف الجديد؟', 'When will the new joiner account be ready?'):
            with self.subTest(question=question):
                original = engine.query(question)
                transport.return_value = {'response': json.dumps({
                    'supported': True, 'document_id': original['citations'][0]['id']})}
                result = engine.query(question, generate=True)
                self.assertTrue(result['generation']['attempted'])
                self.assertFalse(result['generation']['used'])
                self.assertIn('model_selection_rejected_missing_timing', result['trace']['guardrails'])
                self.assertEqual(result['support_assessment'], 'not_assessed')
                self.assertEqual(result['answer_kind'], 'extractive')
                self.assertEqual(result['answer'], original['answer'])
                self.assertEqual(result['timing_notice'], original['timing_notice'])
                self.assertTrue(result['timing_notice'])
                transport.return_value = {'response': '{"supported":false}'}
                withheld = engine.query(question, generate=True)
                self.assertEqual(withheld['status'], 'abstained')
                self.assertEqual(withheld['citations'], [])
                self.assertIsNone(withheld['timing_notice'])

    def test_readiness_notice_follows_displayed_evidence(self):
        for lang, question, provided in (
            ('ar', 'متى يجهز حساب الموظف الجديد؟', 'يجهز حساب الموظف الجديد في اليوم الثاني.'),
            ('en', 'When will the new joiner account be ready?', 'The new joiner account is ready on day two.'),
        ):
            doc = next(d for d in EvidenceIndex().documents if d['id'] == 'HR-03')
            doc.pop('source_sha256')
            doc['id'] = 'LAB-36'
            other = 'ar' if lang == 'en' else 'en'
            doc['text_' + other] += ' ' + provided
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'source.json'
                for supplied in (False, True):
                    if supplied:
                        doc['text_' + lang] += ' ' + provided
                    doc['text'] = f"{doc['title']}\n{doc['text_en']}\n\n{doc['title_ar']}\n{doc['text_ar']}"
                    path.write_text(json.dumps(dict(name='Workshop', synthetic=True, documents=[doc])),
                                    encoding='utf-8')
                    engine = EvidenceEngine(EvidenceIndex(path))
                    for result in engine.compare(question)['results']:
                        with self.subTest(lang=lang, supplied=supplied, method=result['algorithm']):
                            self.assertEqual(result['answer'], doc['text_' + lang])
                            self.assertEqual(result['timing_notice'] is None, supplied)
                            self.assertEqual('readiness_time_unclear' in result['trace']['guardrails'], not supplied)
        for question in ('Who prepares a new joiner account?', 'متى يوقع الموظف الجديد إيصال استلام المعدات؟'):
            result = EvidenceEngine().query(question)
            self.assertEqual(result['status'], 'evidence_found')
            self.assertIsNone(result['timing_notice'])

    def test_different_limit_for_another_item(self):
        docs = []
        for source, title, body in (
            ('SHOP-81', 'Workshop catalog', 'Use up to 35 words for the workshop catalog entry text.'),
            ('SHOP-14', 'Tour program', 'The program text can use 90 words.'),
        ):
            docs.append(dict(id=source, title=title, text_en=body, title_ar='نص', text_ar='تجربة',
                             text=f'{title}\n{body}\n\nنص\nتجربة', language='ar + en', version='1',
                             section='Writing', synthetic=True))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.json'
            path.write_text(json.dumps(dict(name='Workshop', synthetic=True, documents=docs)), encoding='utf-8')
            engine = EvidenceEngine(EvidenceIndex(path))
            question = 'How many words can I use for the workshop catalog entry text?'
            self.assertEqual(len(engine.index.retrieve(question)), 2)
            self.check_answer(engine, question, 'en', docs[0], 3)

    def test_trigger_and_unit(self):
        self.check_change('مين يختار تصاميم الورشة؟', 'تصاميم الورشة',
                          'يستلم المشرف تصاميم الورشة.', 'يختار منسق الورشة تصاميم الورشة.')
        self.check_change('How many minutes does the soldering test take?', 'Soldering test',
                          'Bring soldering test paperwork during the final ten minutes of class.',
                          'The soldering test takes 15 minutes.')
        self.check_change('How long does the welding lesson last?', 'Welding lesson',
                          'Arrive 10 minutes before the welding lesson.', 'The welding lesson lasts 50 minutes.')
        self.check_change('What is the interval between machine inspections?', 'Machine inspections',
                          'Machine inspections are logged within three days.',
                          'The interval between machine inspections is ten days.')
        self.check_change('متى يفتح الحجز لدورة النجارة؟', 'دورة النجارة',
                          'تبدأ دورة النجارة ظهر الأحد.', 'يفتح الحجز لدورة النجارة ظهر الخميس.')
        self.check_change('What is the capacity in liters of the cooling tank?', 'Cooling tank',
                          'The cooling tank has 40 fins.', 'The cooling tank holds 40 liters.')
        self.check_change('كم لتر سعة خزان التبريد؟', 'خزان التبريد',
                          'لخزان التبريد ٨ صمامات.', 'تبلغ سعة خزان التبريد ٨ لترات.')
