"""Paired evidence checks for the hybrid screen, independent of source IDs."""
import json
import tempfile
import unittest
from pathlib import Path

from sanad.detail_review import render
from sanad.engine import EvidenceEngine
from sanad.retrieval import ROOT, EvidenceIndex, tokenize


class DetailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = EvidenceEngine()

    def test_published_detail_tables_match_current_model_free_queries(self):
        self.assertEqual(render() + '\n', (ROOT / 'docs' / 'DETAIL_CHECKS.md').read_text(encoding='utf-8'))

    def test_deadlines_do_not_set_allowances(self):
        for question in (
            'How many paid days of leave do I get?',
            'How many days of leave can I request?',
            'How many leave days can I request?',
            'كم عدد أيام الإجازة المدفوعة؟',
            'كم يوم إجازة أستحق؟',
            'كم يوم يحق لي إجازة في السنة؟',
        ):
            with self.subTest(question=question):
                result = self.engine.query(question)
                self.assertEqual(result['status'], 'abstained')
                self.assertEqual(result['citations'], [])
        for question in (
            'How many days prior to planned leave do I submit my request?',
            'قبل الإجازة بكم يوم أقدم الطلب؟',
            'كم عدد أيام العمل المطلوبة قبل بدء الإجازة المخططة؟',
        ):
            with self.subTest(question=question):
                self.assertEqual(self.engine.query(question)['citations'][0]['id'], 'HR-01')

    def test_general_questions_can_be_answered_without_the_question_noun(self):
        for question, expected in (
            ('What kind of device is required for remote access?', 'SEC-02'),
            ('What conditions apply to remote access?', 'SEC-02'),
            ('Which documents does supplier onboarding require?', 'BUY-01'),
            ('At what purchase amount are two quotes required?', 'BUY-02'),
        ):
            with self.subTest(question=question):
                result = self.engine.query(question)
                self.assertEqual(result['status'], 'evidence_found')
                self.assertEqual(result['citations'][0]['id'], expected)

    def test_list_request_prefers_the_policy_but_keeps_the_retrieval_trace(self):
        question = 'Which documents must a new supplier provide for onboarding?'
        raw = self.engine.index.retrieve(question)
        self.assertEqual([d['id'] for d in raw[:2]], ['FIN-02', 'BUY-01'])
        result = self.engine.query(question)
        leader = result['citations'][0]
        self.assertEqual(leader['id'], 'BUY-01')
        self.assertEqual(leader['rank'], 2)
        self.assertEqual(leader['score'], raw[1]['score'])
        self.assertEqual(set(result['trace']['matched_terms']),
                         set(tokenize(question, True)) & set(tokenize(leader['text'], True)))
        self.assertIn('topic_title_match', result['trace']['guardrails'])
        for condition in ('Is supplier onboarding required before invoice approval?',
                          'هل يشترط تسجيل المورد لاعتماد الفاتورة؟'):
            with self.subTest(question=condition):
                self.assertEqual(self.engine.query(condition)['citations'][0]['id'], 'FIN-02')

    def test_weak_overlap_needs_a_second_word(self):
        # Raw ranking and literal coverage remain auditable after inflection matching.
        for source, question in (
            ('SEC-01', 'How quickly must a lost work phone be reported?'),
            ('SEC-01', 'كم الوقت المسموح للإبلاغ عن سرقة الجهاز؟'),
            ('HR-02', 'كم ساعة أقدر أخصص للتعلم كل شهر؟'),
        ):
            with self.subTest(question=question):
                result = self.engine.query(question)
                self.assertEqual(result['status'], 'evidence_found')
                self.assertEqual(result['citations'][0]['id'], source)
                self.assertLess(result['trace']['coverage_ratio'], .25)
                self.assertIn('inflection_match', result['trace']['guardrails'])
                self.assertEqual(len(result['trace']['matched_terms']), 1)
        # Repeating the same term in another form cannot supply the second match.
        self.assertEqual(self.engine.query('report reported alpha beta gamma')['status'], 'abstained')

    def test_approver_is_not_an_amount(self):
        for question in (
            'What is the maximum compensation for a customer complaint?',
            'ما قيمة التعويض المالي للعميل؟',
            'كم مبلغ التعويض المالي للعميل؟',
            'How much financial compensation is allowed?',
        ):
            with self.subTest(question=question):
                self.assertEqual(self.engine.query(question)['status'], 'abstained')
        for question in ('Who approves financial compensation?', 'من يوافق على التعويض المالي للعميل؟'):
            with self.subTest(question=question):
                self.assertEqual(self.engine.query(question)['citations'][0]['id'], 'OPS-02')

    def test_title_and_topic_do_not_supply_details(self):
        # Change only the body of a single source, keeping questions and ranking fixed.
        source = self.engine.index.documents[0]
        source.pop('source_sha256')
        source.update(title='Parking registration', title_ar='تسجيل المركبات')
        cases = [
            ('Which portal handles parking registration?', 'Cedar'),
            ('ما رقم مكتب تسجيل المركبات؟', '1234'),
            ('What is the maximum fee for parking registration?', '50'),
            ('ما قيمة رسوم تسجيل المركبات؟', '50'),
            ('How many days of parking are allowed?', '20'),
            ('What is the VAT on parking registration?', '15%'),
            ('ما ضريبة تسجيل المركبات؟', '15%'),
            ('Which number should I call for parking registration?', '1234'),
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'example.json'
            for supplied in (False, True):
                en = 'Complete parking registration in person 5 days before arrival. The parking deposit is SAR 2000.'
                ar = 'يجب تسجيل المركبات في المكتب. مبلغ التأمين 2000 ريال.'
                if supplied:
                    en += (' The Cedar portal also handles registration. The maximum fee is SAR 50.'
                           ' Up to 20 days of parking are allowed. VAT is 15%. Call 1234.')
                    ar += ' رقم مكتب تسجيل المركبات 1234. الرسوم 50 ريالاً. الضريبة 15%.'
                source.update(text_en=en, text_ar=ar,
                              text=f"{source['title']}\n{en}\n\n{source['title_ar']}\n{ar}")
                path.write_text(json.dumps({'name': 'Parking', 'synthetic': True, 'documents': [source]}))
                engine = EvidenceEngine(EvidenceIndex(path))
                for question, value in cases:
                    with self.subTest(question=question, supporting_fact=supplied):
                        self.assertEqual(engine.query(question, 'bm25')['status'], 'evidence_found')
                        result = engine.query(question)
                        if supplied:
                            self.assertIn(value, result['answer'])
                        else:
                            self.assertEqual(result['status'], 'abstained')

    def test_duration_questions_need_an_allowance_not_just_a_notice_period(self):
        for q in ('How long is parental leave?', 'How long is paid leave?',
                  'What is the minimum length of leave?', 'How many sick leave days can I submit?',
                  'ما مدة إجازة الأمومة؟', 'ما عدد أيام الإجازة؟', 'كم مدة الإجازة؟'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')
        for q in ('كم عدد الأيام المطلوبة لتقديم طلب إجازة؟', 'How far in advance must I submit planned leave?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['citations'][0]['id'], 'HR-01')

    def test_invoice_procedure_and_missing_amount(self):
        for q in ('ما الإجراء عند اختلاف مبلغ الفاتورة؟',
                  'Does finance pay supplier invoices when the amount is wrong?',
                  'What if the supplier invoice amount is incorrect?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['citations'][0]['id'], 'FIN-02')
        for q in ('What is the invoice mismatch amount?', 'كم المبلغ الصحيح عند اختلاف مبلغ فاتورة المورد؟'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')

    def test_currency_aliases_and_separate_charges(self):
        for q in ('How much is the domestic hotel reimbursement cap in riyals?',
                  'How much is hotel reimbursement in Saudi riyals?',
                  'ما سقف تعويض الفندق بالريال؟', 'ما الحد الأعلى لتعويض الفندق بالريال؟'):
            with self.subTest(question=q):
                self.assertIn('550', self.engine.query(q)['answer'])
        for q in ('How much is the VAT on a hotel reimbursement?', 'ما ضريبة تعويض الفندق؟',
                  'What is the hotel reimbursement cap for Paris?', 'ما سقف تعويض الفندق في الرياض؟'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')

    def test_contact_numbers_are_not_prices_or_deadlines(self):
        for q in ('ما رقم هاتف مدير المشتريات؟', 'ما رقم هاتف مسؤول تعويض الفندق؟',
                  'ما رقم حساب المشتريات؟', 'Which number should I call to report a lost device?',
                  'What is the email address of the IT service desk?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')

    def test_mentions_in_a_disclaimer_can_point_to_a_referral(self):
        for q, destination in (
                ('Who should I contact regarding leave pay?', 'People Operations'),
                ('Who do I contact about annual leave entitlement?', 'People Operations'),
                ('من أتواصل معه لمعرفة رصيد الإجازة؟', 'شؤون الموظفين')):
            with self.subTest(question=q):
                self.assertIn(destination, self.engine.query(q)['answer'])
        for q in ('How much is my leave pay?', 'ما رصيد الإجازة السنوية؟',
                  'Who should I contact about international travel rates?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')

    def test_mixed_language_topics_and_unrelated_requests(self):
        for q in ('كم مدة remote access؟', 'How many days does الوصول عن بعد last?'):
            with self.subTest(question=q):
                result = self.engine.query(q)
                self.assertEqual(result['citations'][0]['id'], 'SEC-02')
                self.assertIn('30 يوماً', result['answer'])
        for q in ('What does remote access require and how long does it last?',
                  'What does remote access require? How long does it last?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['citations'][0]['id'], 'SEC-02')
        for q in ('How do I request leave and what should I do if my laptop is lost?',
                  'How do I request leave? What should I do if my laptop is lost?',
                  'كيف أطلب إجازة؟ متى أبلغ عن فقدان الجهاز؟',
                  'كيف أطلب إجازة ومتى أبلغ عن فقدان الجهاز؟'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')

    def test_inflected_object_can_support_a_list_but_not_an_unmentioned_action(self):
        self.assertEqual(self.engine.query('How long does it take to replace lost devices?')['status'], 'abstained')
        response = self.engine.query('Which registration documents must new suppliers submit?')
        self.assertEqual(response['citations'][0]['id'], 'BUY-01')

    def test_notice_determiners_are_separate_from_leave_types(self):
        for q in ('How much notice is required for a leave request?',
                  'How many days of notice are required for a leave request?',
                  'How many days of notice are required for the planned leave request?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['citations'][0]['id'], 'HR-01')
        for q in ('How many days of notice are required for a parental leave request?',
                  'How much notice is required for my parental leave?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')

    def test_conditional_amounts_do_not_request_a_sum(self):
        for q in ('What happens if the amount on my supplier invoice is different?',
                  'What happens when the amount differs on the supplier invoice?',
                  'What should Finance do if the supplier invoice amount differs?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['citations'][0]['id'], 'FIN-02')

    def test_question_categories_accept_singular_and_plural_forms(self):
        for q, policy in (
                ('Which teams are responsible for supplier onboarding?', 'BUY-01'),
                ('Which departments are responsible for supplier onboarding?', 'BUY-01'),
                ('Which kinds of devices may access the internal document store?', 'SEC-02'),
                ('Which type of device can access the internal document store?', 'SEC-02')):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['citations'][0]['id'], policy)

    def test_expense_category_is_distinct_from_destination(self):
        q = 'How much does the company reimburse for lodging on domestic trips?'
        for variant in (q, q.upper(), q.title()):
            with self.subTest(question=variant):
                self.assertEqual(self.engine.query(variant)['citations'][0]['id'], 'FIN-03')
        for q in ('What is the hotel reimbursement cap for Paris?',
                  'What is the hotel reimbursement cap for paris?',
                  'What is the travel reimbursement rate in London?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')

    def test_reporting_instruction_does_not_supply_a_different_action_or_number(self):
        for q in ('كم مدة استبدال الجهاز المفقود؟', 'كم مدة تصليح الجهاز المفقود؟',
                  'What is the number to call for a lost device?',
                  'What number do I dial to report a lost device?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['status'], 'abstained')
        for q in ('كم مدة الإبلاغ عن فقدان الجهاز؟', 'Who should I call about a lost device?'):
            with self.subTest(question=q):
                self.assertEqual(self.engine.query(q)['citations'][0]['id'], 'SEC-01')
