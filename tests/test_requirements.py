"""Exercise selected evidence and counterfactual policy text through the public engine."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sanad.detail_review import REGRESSION, load_cases
from sanad.engine import EvidenceEngine
from sanad.retrieval import EvidenceIndex, tokenize


class RequirementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = EvidenceEngine()
        cls.documents = {doc['id']: doc for doc in cls.engine.index.documents}

    def test_every_development_label_with_generation_off(self):
        # Keep the original 64 later questions and their reasons byte for byte.
        self.assertEqual(hashlib.sha256(REGRESSION.read_bytes()).hexdigest(),
                         'd948deafaf3fbadb1f579aa6a8c0a0e8b03e6a4ff515a99f05f7498372007640')
        for row in load_cases():
            with self.subTest(group=row['set'], question=row['question']):
                result = self.engine.query(row['question'], 'hybrid', 3, generate=False)
                self.assertEqual(row['language'], result['trace']['query_language'])
                self.assertFalse(result['generation']['attempted'])
                expected = row['expected_source']
                if expected == '-':
                    self.assertEqual(result['status'], 'abstained')
                    self.assertEqual(result['citations'], [])
                    self.assertEqual(result['answer_kind'], 'none')
                else:
                    self.assertEqual(result['status'], 'evidence_found')
                    self.assertEqual([source['id'] for source in result['citations']], [expected])
                    self.assertEqual(result['answer'], self.documents[expected]['text_' + row['language']])

    def test_expanded_rank_and_original_query_coverage_are_reproducible(self):
        for question in ('Who should I alert if my work phone was stolen?',
                         'وش الأوراق المطلوبة لتسجيل المورد الجديد؟'):
            with self.subTest(question=question):
                result = self.engine.compare(question)['results'][1]
                trace = result['trace']
                self.assertIn('query_expansion', trace['guardrails'])
                self.assertNotEqual(question, trace['ranking_query'])
                raw = self.engine.index.retrieve(trace['ranking_query'])
                for source in result['citations']:
                    doc = raw[source['rank'] - 1]
                    self.assertEqual(source['id'], doc['id'])
                    self.assertEqual(source['score'], doc['score'])
                    self.assertEqual(source['source_sha256'], doc['source_sha256'])
                selected = result['citations'][0]
                terms = set(tokenize(question, True))
                literal = terms & set(tokenize(selected['text'], True))
                self.assertEqual(trace['query_terms'], sorted(terms))
                self.assertEqual(trace['matched_terms'], sorted(literal))
                self.assertEqual(trace['coverage_ratio'], round(len(literal) / len(terms), 4))

    @patch('sanad.engine.model_status', side_effect=AssertionError('Withheld facts must skip generation'))
    def test_a_missing_detail_cannot_reach_the_selector(self, status):
        for question in ('Who issues safety shoes to warehouse visitors?',
                         'من يعتمد تعليق حذف محادثات الدعم؟',
                         'How long does the operations manager have to approve compensation?',
                         'How much can I spend on paid courses each year?',
                         'What is the deadline for approving a leave request?',
                         'How much notice do I have to give before adoption leave?'):
            for k in (1, 3, 5):
                with self.subTest(question=question, k=k):
                    result = self.engine.query(question, top_k=k, generate=True)
                    self.assertEqual(result['status'], 'abstained')
                    self.assertEqual(result['citations'], [])
                    self.assertFalse(result['generation']['attempted'])
                    self.assertFalse(result['generation']['used'])
        status.assert_not_called()

    def test_context_words_are_not_questions(self):
        for question, expected in (
            ('When does remote access expire if I do not renew?', 'SEC-02'),
            ('How do I request access to my suspended account?', 'SEC-03'),
            ('How long is remote access valid after approval?', 'SEC-02'),
            ('كم مدة صلاحية الوصول عن بعد بعد الموافقة؟', 'SEC-02'),
            ('What is the deadline to submit a planned leave request?', 'HR-01'),
            ('How much learning time do employees get per month?', 'HR-02'),
            ('Where do warehouse visitors register?', 'OPS-03'),
            ('Does IT revoke my sessions if I lose my device?', 'SEC-01'),
            ('هل يلغي فريق التقنية الجلسات النشطة إذا ضاع جهازي؟', 'SEC-01'),
            ('If I make a customer complaint when should it be acknowledged?', 'OPS-02'),
            ('When should leave requests be submitted?', 'HR-01'),
            ('What must I provide for supplier onboarding?', 'BUY-01'),
            ('وقت تسجيل مورد جديد، أي فريق يتحقق من بيانات السداد؟', 'BUY-01'),
        ):
            with self.subTest(question=question):
                self.assertEqual(self.engine.query(question)['citations'][0]['id'], expected)

    def test_approval_thresholds_apply_only_to_the_stated_range(self):
        for question, supported in (
            ('Who approves purchases under SAR 2000?', True),
            ('Who approves purchases of SAR 1999.99?', True),
            ('Who approves purchases of SAR 2000 or more?', False),
            ('من يوافق على مشتريات أقل من ٢٠٠٠ ريال؟', True),
            ('من يوافق على مشتريات بمبلغ ٢٠٠٠ ريال أو أكثر؟', False),
        ):
            with self.subTest(question=question):
                result = self.engine.query(question)
                self.assertEqual([c['id'] for c in result['citations']], ['BUY-02'] if supported else [])

    def test_expiry_is_not_renewal_processing_time(self):
        for question in ('How long does renewal of remote access take?',
                         'What is the deadline for renewing remote access?',
                         'كم وقت تجديد الوصول عن بعد؟'):
            with self.subTest(question=question):
                self.assertEqual(self.engine.query(question)['status'], 'abstained')

    def check_change(self, policy, question, unrelated, fact):
        """Keep the same title, distractor and opposite-language evidence in both versions."""
        source = self.documents[policy].copy()
        source.pop('source_sha256')
        source['id'] = 'CUSTOM-87'
        lang = 'ar' if '؟' in question else 'en'
        other = 'en' if lang == 'ar' else 'ar'
        source['text_' + other] += ' ' + fact
        original = source['text_' + lang] + ' ' + unrelated
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'example.json'
            for supplied in (False, True):
                with self.subTest(question=question, supplied=supplied):
                    source['text_' + lang] = original + (' ' + fact if supplied else '')
                    source['text'] = f"{source['title']}\n{source['text_en']}\n\n{source['title_ar']}\n{source['text_ar']}"
                    path.write_text(json.dumps({'name': 'Test', 'synthetic': True, 'documents': [source]}),
                                    encoding='utf-8')
                    engine = EvidenceEngine(EvidenceIndex(path))
                    self.assertTrue(engine.index.retrieve(question))
                    result = engine.query(question)
                    if supplied:
                        self.assertEqual(result['status'], 'evidence_found')
                        self.assertEqual(result['citations'][0]['id'], source['id'])
                        self.assertEqual(result['answer'], source['text_' + lang])
                    else:
                        self.assertEqual(result['status'], 'abstained')
                        self.assertEqual(result['citations'], [])

    def test_deadlines_stay_with_the_event(self):
        self.check_change('OPS-01', 'How many days does shipment review take?',
                          'Review the incident. Finance pays in 3 business days.',
                          'The shipment review takes 3 business days.')
        self.check_change('SEC-02', 'How far ahead do I apply to renew remote access?',
                          'Set a new password 3 days before the meeting.',
                          'Send the renewal request 3 days before expiry.')
        self.check_change('SEC-02', 'متى أقدم طلب تجديد الوصول عن بعد؟',
                          'أبلغ عن فقدان الجهاز خلال ساعة.',
                          'قدم طلب التجديد قبل انتهاء الوصول بعشرة أيام.')
        self.check_change('DATA-02', 'What is the maximum access period for a vendor?',
                          'Expense reports are due within 10 days.',
                          'Vendor access lasts a maximum of 15 days.')

    def test_roles_are_attached_to_the_approval(self):
        self.check_change('DATA-01', 'Who approves an investigation hold on support transcripts?',
                          'The legal team approves expense reports.',
                          'The legal team approves each investigation hold.')
        self.check_change('DATA-01', 'من يوافق على تعليق حذف محادثات الدعم؟',
                          'يشترط الحصول على موافقة مسبقة.',
                          'يوافق مدير الأمن على تعليق حذف محادثات الدعم.')
        self.check_change('OPS-03', 'Who issues safety shoes to warehouse visitors?',
                          'The warehouse issues a receipt.',
                          'Reception issues safety shoes to visitors.')

    def test_qualifiers_and_destinations_belong_to_the_requested_object(self):
        self.check_change('SEC-03', 'Can I reset my password using a security key?',
                          'Security keys open the office door.', 'Use a security key for a password reset.')
        self.check_change('SEC-03', 'هل يمكنني استخدام البصمة لاستعادة الحساب؟',
                          'يسجل الحضور بالبصمة.', 'يمكن استخدام البصمة لاستعادة الحساب.')
        self.check_change('BUY-01', 'Where do I upload the signed confidentiality agreement?',
                          'Upload a photo to the reception portal.',
                          'Upload the signed agreement to the contracts portal.')
        self.check_change('BUY-01', 'أين أرفع اتفاقية السرية؟',
                          'ارفع البلاغ في منصة الدعم.', 'ارفع الاتفاقية على البوابة.')
        self.check_change('DATA-01', 'Where are support transcripts stored?',
                          'Access logs are stored in Madrid.', 'Support transcripts are stored in Cairo.')
        self.check_change('HR-01', 'What email address should I use to ask People Operations about annual leave pay?',
                          'Report network incidents to alerts@demo.test.', 'Email People Operations at hr@demo.test.')

    def test_prices_and_allowances_are_not_interchangeable(self):
        self.check_change('HR-02', 'What is the annual budget for paid courses?',
                          'The annual marketing budget is SAR 400.', 'The annual budget for paid courses is SAR 600.')
        self.check_change('FIN-03', 'What rate applies for meals on domestic trips?',
                          'Meals are ordered in advance.', 'Meals on domestic trips cost SAR 50 per day.')
        self.check_change('FIN-03', 'هل تجوز الوجبات في السفر المحلي؟',
                          'توفر الوجبات خلال الاجتماعات.', 'تسمح الشركة بالوجبات في السفر المحلي.')
