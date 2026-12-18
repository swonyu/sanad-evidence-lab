"""Exercise selected evidence and counterfactual policy text through the public engine."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sanad.detail_review import CASES, CONTEXT, DEPTH, FOLLOWUP, REGRESSION, TRANSFER, load_cases
from sanad.engine import EvidenceEngine
from sanad.retrieval import EvidenceIndex, tokenize


class RequirementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = EvidenceEngine()
        cls.documents = {doc['id']: doc for doc in cls.engine.index.documents}

    def test_every_development_label_with_generation_off(self):
        # All seven sets informed development. Keep the original questions and labels.
        self.assertEqual(hashlib.sha256(CASES.read_bytes()).hexdigest(),
                         '6f2ef2469275ff3cdf98805a8ed0b5111b62afacddd791c304031d2d45ba97a1')
        self.assertEqual(hashlib.sha256(CONTEXT.read_bytes()).hexdigest(),
                         'd0be4798400b63eefbe3235cc55cf0ef6d350e093333d39d5b0730bd7fdb1873')
        self.assertEqual(hashlib.sha256(FOLLOWUP.read_bytes()).hexdigest(),
                         '614b013c72914610e48b02a607df8508555697d1f827f98601237c1a5fd42a66')
        self.assertEqual(hashlib.sha256(TRANSFER.read_bytes()).hexdigest(),
                         'c58d8411fcf1307930920cb4b260e8b329eaf6fb783ad013625bee353c40548c')
        self.assertEqual(hashlib.sha256(DEPTH.read_bytes()).hexdigest(),
                         'ce9db791cae0d1b457269f964de21832a5cc95d67ea011f28b3324bbc7f9e6f5')
        self.assertEqual(hashlib.sha256(REGRESSION.read_bytes()).hexdigest(),
                         'd948deafaf3fbadb1f579aa6a8c0a0e8b03e6a4ff515a99f05f7498372007640')
        rows = load_cases()
        self.assertEqual(len(rows), 384)
        transfer = [row['expected_source'] for row in rows if row['set'] == 'G']
        self.assertCountEqual(transfer, [*self.documents, *(['-'] * 16)])
        for row in rows:
            for k in (1, 3, 5):
                with self.subTest(group=row['set'], question=row['question'], k=k):
                    result = self.engine.query(row['question'], 'hybrid', k, generate=False)
                    self.assertEqual(row['language'], result['trace']['query_language'])
                    self.assertFalse(result['generation']['attempted'])
                    query = result['trace']['ranking_query']
                    retrieved = self.engine.index.retrieve(query, top_k=k)
                    for source in result['citations'] + result['related_sources']:
                        self.assertIn(source['rank'], range(1, k + 1))
                        original = retrieved[source['rank'] - 1]
                        self.assertEqual(source, {key: original[key] for key in source})
                    expected = row['expected_source']
                    if expected == '-':
                        self.assertEqual(result['status'], 'abstained')
                        self.assertEqual(result['citations'], [])
                        self.assertEqual(result['answer_kind'], 'none')
                    else:
                        self.assertEqual(result['status'], 'evidence_found')
                        self.assertEqual([source['id'] for source in result['citations']], [expected])
                        self.assertEqual(result['answer'], self.documents[expected]['text_' + row['language']])

    def test_retry_keeps_the_requested_cutoff(self):
        index = self.engine.index
        question = 'وش الأوراق المطلوبة لتسجيل المورد الجديد؟'
        with patch.object(index, 'retrieve', wraps=index.retrieve) as search:
            result = self.engine.query(question, top_k=1)
        self.assertIn('query_expansion', result['trace']['guardrails'])
        self.assertEqual([call.args for call in search.call_args_list],
                         [(question, 'hybrid', 1), (result['trace']['ranking_query'], 'hybrid', 1)])
        self.assertEqual([doc['id'] for doc in result['citations']], ['BUY-01'])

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

    def check_selection(self, question, expected):
        for k in (1, 3, 5):
            with self.subTest(question=question, k=k):
                result = self.engine.query(question, top_k=k)
                self.assertEqual(result['status'], 'evidence_found' if expected else 'abstained')
                self.assertEqual([c['id'] for c in result['citations']], [expected] if expected else [])

    def test_approval_thresholds_apply_only_to_the_stated_range(self):
        for question, supported in (
            ('Who approves purchases under SAR 2000?', True),
            ('Who approves purchases of SAR 1999.99?', True),
            ('Who approves purchases of SAR 2000 or more?', False),
            ('من يوافق على مشتريات أقل من ٢٠٠٠ ريال؟', True),
            ('من يوافق على مشتريات بمبلغ ٢٠٠٠ ريال أو أكثر؟', False),
        ):
            self.check_selection(question, 'BUY-02' if supported else None)

    def test_approval_uses_the_price_instead_of_the_item_count(self):
        for price, supported in (
            ('SAR 1,500', True), ('1,500 riyals', True), ('SAR 2000', False), ('2500 SAR', False),
            ('SAR 2500', False), ('2 thousand riyals', False), ('SAR 2 thousand', False),
        ):
            question = f'Who approves a purchase of 3 printers for {price}?'
            self.check_selection(question, 'BUY-02' if supported else None)
        for price, supported in (
            ('ألف وخمسمية', True), ('١٬٥٠٠', True), ('ألفين', False),
            ('ألفين وخمسمية', False), ('٢٬٥٠٠', False), ('خمسين ألف', False),
        ):
            question = f'بنشتري ٣ طابعات ب{price} ريال، مين لازم يوافق على الشراء؟'
            self.check_selection(question, 'BUY-02' if supported else None)

    def test_unit_price_requires_an_explicit_order_total(self):
        for question, supported in (
            ('Who approves a purchase of 3 printers for SAR 1500 each?', False),
            ('Who approves a purchase of 3 chairs for SAR 400 per chair?', False),
            ('Do I need approval for a purchase of 3 monitors for SAR 1500 each?', False),
            ('Who approves a purchase of 3 printers for SAR 500 each, order total SAR 1500?', True),
            ('Who approves a purchase of 3 printers for SAR 1500 each, order total SAR 4500?', False),
            ('من يوافق على شراء ٣ طابعات بقيمة ١٥٠٠ ريال لكل طابعة؟', False),
            ('من يوافق على شراء ٣ شاشات بقيمة ١٥٠٠ ريال للشاشة؟', False),
            ('من يوافق على شراء ٣ طابعات بقيمة ٥٠٠ ريال لكل طابعة وإجمالي الطلب ١٥٠٠ ريال؟', True),
        ):
            self.check_selection(question, 'BUY-02' if supported else None)

    def test_expiry_is_not_renewal_processing_time(self):
        for question in ('How long does renewal of remote access take?',
                         'What is the deadline for renewing remote access?',
                         'كم وقت تجديد الوصول عن بعد؟'):
            with self.subTest(question=question):
                self.assertEqual(self.engine.query(question)['status'], 'abstained')

    def check_change(self, policy, question, unrelated, fact, *, body=None):
        """Keep the same title, distractor and opposite-language evidence in both versions."""
        source = self.documents[policy].copy()
        source.pop('source_sha256')
        source['id'] = 'CUSTOM-87'
        lang = 'ar' if '؟' in question else 'en'
        other = 'en' if lang == 'ar' else 'ar'
        source['text_' + other] += ' ' + fact
        original = (body or source['text_' + lang]) + ' ' + unrelated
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

    def test_acceptable_proof_and_signature_method_belong_to_the_document(self):
        self.check_change('SEC-03', 'Which documents count as proof of identity for an account recovery?',
                          'Show a badge for warehouse entry.',
                          'A passport is accepted as proof of identity for account recovery.')
        self.check_change('BUY-01', 'هل يمكن توقيع اتفاقية السرية إلكترونيا عند تسجيل المورد؟',
                          'يمكن للمورد توقيع الفاتورة إلكترونيا.',
                          'يمكن توقيع اتفاقية السرية إلكترونيا.')
        self.check_change('BUY-01', 'Can the supplier sign the confidentiality agreement electronically?',
                          'The supplier signs delivery receipts electronically.',
                          'Suppliers may sign the confidentiality agreement electronically.')

    def test_cancel_the_report_and_contact_the_supplier(self):
        self.check_change('SEC-01', 'هل يمكنني إلغاء بلاغ فقدان الجهاز؟',
                          'يلغي الفريق الجلسات ويسجل البلاغ.',
                          'لإلغاء بلاغ فقدان الجهاز بعد العثور عليه اتصل بمكتب خدمات تقنية المعلومات.')
        self.check_change('BUY-01', 'Who contacts the supplier?',
                          'The directory lists the company contact.',
                          'Procurement contacts the supplier.')
        self.check_change('FIN-02', 'من يتواصل مع المورد لتصحيح الفاتورة؟',
                          'يتواصل المدير مع المورد بشأن السجل التجاري.',
                          'يتواصل فريق المالية مع المورد لتصحيح الفاتورة.')

    def test_an_earlier_step_cannot_supply_a_later_deadline(self):
        self.check_change('OPS-02', 'After acknowledging a customer complaint, what is the deadline for resolution?',
                          'The resolution of a billing dispute takes 2 days.',
                          'The deadline for complaint resolution is 5 days.')
        self.check_change('FIN-01', 'My expense claim entered the payment batch. How many days until it reaches my bank?',
                          'A supplier invoice takes 3 business days to reach the bank.',
                          'Expense reimbursements reach the employee’s bank account within 4 business days.')
        self.check_change('HR-01', 'أرسلت طلب الإجازة، كم يوم عند المدير عشان يرد على الطلب؟',
                          'يرد المدير على طلب تعديل المشتريات خلال 5 أيام.',
                          'يرد المدير على طلب الإجازة خلال يومين.')
        self.check_change('OPS-03', 'متى يبدأ استقبال زوار المستودع يوم الأحد؟',
                          'يبدأ استقبال زوار المستودع يوم الخميس الساعة 8.',
                          'يبدأ استقبال زوار المستودع يوم الأحد الساعة 9.')

    def test_age_and_allowance_need_their_own_evidence(self):
        self.check_change('BUY-02', 'How old can a written purchase quote be when submitted?',
                          'Visitor badges remain valid for 30 days.',
                          'Written quotes must be less than 15 days old.')
        self.check_change('BUY-01', 'How recent must the supplier business registration copy be?',
                          'An invoice can be 10 days old.',
                          'The registration copy must be issued within the past 3 months.')
        self.check_change('HR-02', 'ما الحد السنوي لميزانية الدورات المدفوعة؟',
                          'ميزانية التسويق السنوية 300 ريال.',
                          'الحد السنوي لميزانية الدورات المدفوعة لكل موظف 500 ريال.')

    def test_subjects_in_background_and_conditions(self):
        for question, expected in (
            ('Who confirms coverage for a planned week off?', 'HR-01'),
            ('Who can take paid days off?', None),
            ('I need a policy for warehouse access. Who authorizes vendor access?', None),
            ('What approval is required for a paid course?', 'HR-02'),
            ('What is the customer complaint response time?', 'OPS-02'),
            ('How much is the fee for a paid course?', None),
            ('My manager and I agreed on a learning plan. What approval do I need for a club membership fee?', None),
            ('My manager and I agreed on a learning plan. What extra approval do I need for a visa fee?', None),
            ('What is the maximum course fee allowed without approval?', None),
            ('هل شراء أجهزة للمستودع بـ٢١٠٠ ريال يحتاج موافقة المدير؟', None),
            ('اشترينا معدات للمستودع، هل يمكن لزوار المستودع استخدام المصعد؟', None),
        ):
            with self.subTest(question=question):
                result = self.engine.query(question, top_k=1)
                self.assertEqual([c['id'] for c in result['citations']], [expected] if expected else [])

    def test_fees_belong_to_the_item_being_priced(self):
        self.check_change('SEC-01', 'Does the company charge me for a replacement if my device is stolen?',
                          'Device repairs are free.', 'There is no charge for a replacement device after theft.')
        self.check_change('OPS-03', 'What does a warehouse visitor need to pay for a badge?',
                          'Warehouse visitors pay for parking.', 'A visitor badge costs SAR 5.')
        self.check_change('HR-02', 'هل هناك سقف سنوي لرسوم الدورات المدفوعة؟',
                          'سقف رسوم المواقف 100 ريال.', 'السقف السنوي لرسوم الدورات المدفوعة 2000 ريال.')

    def test_actions_require_the_matching_object(self):
        self.check_change('SEC-01', 'إذا لقيت الجهاز كيف أقفل بلاغ فقدانه؟',
                          'يمكن إغلاق الحساب.', 'لإغلاق بلاغ فقدان الجهاز اتصل بمكتب الخدمات.')
        self.check_change('OPS-01', 'Where should the driver take a damaged parcel after filing an incident report?',
                          'Take the incident report to the lead.', 'Take the damaged parcel to the returns counter.')
        self.check_change('OPS-02', 'كم يوم عند العميل عشان يعترض على نتيجة الشكوى؟',
                          'للموظف الاعتراض على التقييم خلال 3 أيام.',
                          'للعميل الاعتراض على نتيجة الشكوى خلال ثلاثة أيام.')
        self.check_change('HR-01', 'كيف أعدل تاريخ بداية إجازة سبق واعتمدها مديري؟',
                          'يمكن تعديل تاريخ بداية التدريب من بوابة التدريب.',
                          'يمكن تعديل تاريخ بداية الإجازة المعتمدة من بوابة شؤون الموظفين.')
        self.check_change('HR-03', 'Can a new hire choose between a Mac and a Windows laptop?',
                          'Windows and Mac computers are available for presentations.',
                          'Each new hire can choose a Mac or Windows laptop.')

    def test_frequency_needs_the_event_and_its_object(self):
        self.check_change('DATA-02', 'How often must we audit a vendor’s access to customer data?',
                          'Procurement audits supplier invoices every six months.',
                          'Security audits vendor access every six months.')
        self.check_change('BUY-01', 'How often must a supplier resubmit its business registration?',
                          'Registered suppliers must resubmit insurance paperwork annually.',
                          'Suppliers resubmit the business registration annually.')

    def test_a_named_format_or_channel_belongs_to_the_requested_task(self):
        self.check_change('FIN-01', 'Which file formats can I use for expense receipts?',
                          'Save the payment report in PDF format.', 'Expense receipts can be PDF or JPEG files.')
        self.check_change('BUY-01', 'وش القنوات المعتمدة للتحقق من بيانات السداد وقت تسجيل مورد جديد؟',
                          'يتسلم المورد إشعار السداد عبر البريد الإلكتروني.',
                          'يتحقق الفريق المالي من بيانات السداد عبر بوابة البنك أو الهاتف.')

    def test_checks_and_corrections_need_their_own_evidence(self):
        self.check_change('OPS-01', 'كم يستغرق فحص الشحنة التالفة بعد ما نرفع البلاغ؟',
                          'يستغرق فحص الجهاز يومين.', 'يستغرق فحص الشحنة التالفة ثلاثة أيام.')
        self.check_change('FIN-02', 'مين مسؤول عن تصحيح فاتورة المورد إذا المبلغ ما طابق أمر الشراء؟',
                          'يصحح الفريق المالي بيانات المورد.', 'يصحح المورد الفاتورة عند اختلاف المبلغ.')

    def test_a_collection_or_submission_time_is_not_a_place(self):
        self.check_change('HR-01', 'وين أقدم طلب الإجازة المخطط لها؟',
                          'يقدم الموظف طلب الإجازة في أسبوع العمل الأول.',
                          'يقدم الموظف طلب الإجازة عبر بوابة الموارد البشرية.')
        self.check_change('HR-03', 'من وين يستلم الموظف الجديد لابتوب الدوام؟',
                          'يستلم الموظف الجديد اللابتوب في يومه الأول.',
                          'يستلم الموظف الجديد الحاسوب من مكتب تقنية المعلومات.')

    def test_compensation_repository_and_hotel_context(self):
        for question, expected in (
            ('Can I use my own laptop to access the internal document store?', 'SEC-02'),
            ('Who signs off on a cash payment to settle a customer complaint?', 'OPS-02'),
            ('عندي رحلة عمل داخل المملكة كم أقصى مبلغ يعوضوني عن ليلة بالفندق؟', 'FIN-03'),
            ('عندي رحلة عمل خارج المملكة كم أقصى مبلغ يعوضوني عن ليلة بالفندق؟', None),
        ):
            self.check_selection(question, expected)

    def test_multiple_relevant_sources_remain_available(self):
        results = self.engine.query('access', top_k=3)
        self.assertEqual([c['id'] for c in results['citations']], ['SEC-02', 'DATA-02'])
        for question, expected in (
            ('What happens to my active sign-ins when I report a missing work laptop?', 'SEC-01'),
            ('متى يوقّع الموظف الجديد على استلام العهدة؟', 'HR-03'),
        ):
            with self.subTest(question=question):
                result = self.engine.query(question, top_k=5)
                self.assertEqual([c['id'] for c in result['citations']], [expected])

    def test_spoken_purchase_amounts_follow_the_loaded_threshold(self):
        doc = self.documents['BUY-02'].copy()
        doc.pop('source_sha256')
        doc['id'] = 'CUSTOM-17'
        original = doc['text_ar']
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'threshold.json'
            for threshold in (1200, 2000, 3000):
                doc['text_ar'] = original.replace('2000', str(threshold))
                doc['text'] = f"{doc['title']}\n{doc['text_en']}\n\n{doc['title_ar']}\n{doc['text_ar']}"
                path.write_text(json.dumps({'name': 'Threshold', 'synthetic': True, 'documents': [doc]}))
                engine = EvidenceEngine(EvidenceIndex(path))
                for wording, amount in (('ألف', 1000), ('ألف وخمسمية', 1500), ('ألفين', 2000),
                                        ('ألفين وخمسمئة', 2500), ('ثلاثة آلاف', 3000), ('٢٬٥٠٠', 2500)):
                    with self.subTest(threshold=threshold, wording=wording):
                        q = f'بنشتري طابعة ب{wording} ريال، مين لازم يوافق على الشراء؟'
                        result = engine.query(q, top_k=1)
                        self.assertEqual(result['status'], 'evidence_found' if amount < threshold else 'abstained')

    def test_booking_routes_and_charge_variants(self):
        for q, expected in (
            ('عندي مهمة عمل من الدمام لأبها، آخذ موافقة مين قبل ما أحجز؟', 'FIN-03'),
            ('عندي مهمة عمل من الرياض إلى جدة، آخذ موافقة مين قبل ما أحجز؟', 'FIN-03'),
            ('عندي مهمة عمل من الرياض للدمام، آخذ موافقة مين قبل ما أحجز؟', 'FIN-03'),
            ('عندي مهمة عمل من الدمام لباريس، آخذ موافقة مين قبل ما أحجز؟', None),
            ('Do I need approval before booking a trip from London to Paris?', None),
            ('After an incident, is there a charge to replace my stolen computer?', None),
            ('Where should damaged shipments go after the incident is reported?', None),
            ('May a new employee choose the laptop operating system?', None),
            ('Can I choose an Apple laptop instead of a PC as a new hire?', None),
            ('What does our new warehouse hire need to pay for a visitor badge?', None),
        ):
            self.check_selection(q, expected)

    def test_alternate_wording_and_purchase_tiers(self):
        for question, expected in (
            ('How long do we have for resolving customer complaints?', None),
            ('فقدت إيصال مصاريف العمل، وش الموافقة اللي أحتاجها لتقديم المطالبة؟', 'FIN-01'),
            ('بشتري شاشة بـ٢٬٢٠٠ ريال، كم عرض سعر مكتوب أحتاج؟', 'BUY-02'),
            ('بشتري كرسي بـ١٬٩٩٩ ريال، كم عرض سعر مكتوب أحتاج؟', None),
            ('How many written quotes do I need for a purchase of SAR 1800?', None),
        ):
            self.check_selection(question, expected)

    def test_resolution_requires_its_own_deadline(self):
        self.check_change('OPS-02', 'What is the deadline for closing a customer complaint?',
                          'Resolve an invoice dispute in 3 days. Complaint resolution is mandatory.',
                          'Resolve the customer complaint within 4 days.')

    def test_lost_receipt_requires_the_relevant_approval(self):
        self.check_change('FIN-01', 'ضاع إيصال مصاريف العمل، وش الموافقة المطلوبة لرفع المطالبة؟',
                          'تشترط الرحلات موافقة مالية مكتوبة. احتفظ بالإيصالات.',
                          'يلزم الحصول على موافقة مدير المالية في حال فقدان الإيصال.',
                          body='تتطلب المطالبة بتعويض المصروفات إيصالاً واضحاً.')
        self.check_change('FIN-01', 'What approval do I need if my expense receipt is missing?',
                          'Finance approval is needed for missing invoices.',
                          'Lost expense receipts require manager approval.',
                          body='Submit an expense claim with a receipt.')

    def test_rates_need_an_amount_for_the_requested_unit(self):
        self.check_change('FIN-03', 'What is the mileage rate for domestic business travel?',
                          'The mileage log is mandatory.',
                          'The mileage rate for domestic business travel is SAR 1 per km.')
        self.check_change('FIN-03', 'How much can I claim per kilometer on domestic business travel?',
                          'Travel is reimbursed at SAR 2 per mile. Record every kilometre.',
                          'We reimburse SAR 0.75 per km for domestic travel.')
        self.check_change('FIN-03', 'How much can I claim per kilometre for my own car on a domestic trip?',
                          'Taxis cost SAR 4 per kilometre.',
                          'Private cars are reimbursed at SAR 0.65 per kilometre.')
        self.check_change('FIN-03', 'كم تعويض السفر المحلي لكل كيلومتر؟',
                          'بدل السفر المحلي ١٠٠ ريال لليوم.',
                          'تعويض السفر المحلي بالسيارة ٢ ريال لكل كيلومتر.')

    def test_email_must_be_for_the_requested_process(self):
        for question in ('على أي بريد أرسل مستندات تسجيل المورد؟',
                         'لأي بريد إلكتروني أرسل مستندات تسجيل المورد الجديد؟'):
            self.check_selection(question, None)
            self.check_change('BUY-01', question,
                              'لإرسال فواتير المورد راسل bills@example.test.',
                              'أرسل مستندات تسجيل المورد إلى join@example.test.')
        for question in ('Which email should I use for supplier onboarding documents?',
                         'Which approved email should I use for supplier onboarding documents?'):
            self.check_selection(question, None)
            self.check_change('BUY-01', question,
                              'Send supplier invoices to bills@example.test.',
                              'Send supplier onboarding documents to join@example.test.')

    def test_quote_counts_follow_the_loaded_threshold_and_form(self):
        self.check_change('BUY-02', 'بشتري شاشة بـ٣٬٢٥٠ ريال، كم عرض سعر مكتوب أحتاج؟',
                          'المشتريات الأقل من ٣٠٠٠ ريال تتطلب عرضي أسعار مكتوبين.',
                          'المشتريات بمبلغ ٣٠٠٠ ريال أو أكثر تتطلب مراجعة وثلاثة عروض أسعار مكتوبة.',
                          body='تخضع المشتريات لمراجعة سنوية.')
        self.check_change('BUY-02', 'بشتري شاشة بـ٢٬٨٠٠ ريال، كم عرض سعر مكتوب أحتاج؟',
                          'المشتريات بمبلغ ٣٠٠٠ ريال أو أكثر تحتاج عرضي أسعار مكتوبين.',
                          'المشتريات الأقل من ٣٠٠٠ ريال تتطلب عرض سعر مكتوبا واحدا.',
                          body='تخضع المشتريات لمراجعة سنوية.')
        self.check_change('BUY-02', 'How many written quotes are required for a purchase of SAR 3200?',
                          'Purchases of SAR 3000 or more require two verbal quotes.',
                          'Purchases of SAR 3000 or more require three written quotes.',
                          body='Consolidate purchase orders before review.')

    def test_personal_mileage_cannot_borrow_a_fleet_or_courier_rate(self):
        self.check_change('FIN-03', 'How much can I claim per kilometre for my own vehicle on domestic travel?',
                          'Employees may drive personal cars. Company truck mileage is SAR 2 per kilometre.',
                          'Employee mileage is reimbursed at SAR 0.90 per kilometre.')
        self.check_change('FIN-03', 'كم تعويض السفر المحلي بسيارتي لكل كيلومتر؟',
                          'تبلغ تكلفة الشحن المحلي ٣ ريال لكل كيلومتر.',
                          'تعويض السفر بالسيارة الشخصية ٢ ريال لكل كيلومتر.')
