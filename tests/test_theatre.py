"""Frozen theatre questions and controlled changes in unrelated policies."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from sanad.engine import EvidenceEngine
from sanad.retrieval import ROOT, EvidenceIndex


class TheatreTests(unittest.TestCase):
    def check_result(self, engine, question, lang, expected, k=1):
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
        folder = ROOT / 'data' / 'theatre'
        book, cases = folder / 'book.json', folder / 'cases.json'
        engine = EvidenceEngine(EvidenceIndex(book))
        self.assertEqual(engine.index.fingerprint, '2edd7c997056d413185414ed43d9b84abd9278b133e989c79cac60aa6535f66d')
        self.assertEqual(hashlib.sha256(cases.read_bytes()).hexdigest(),
                         '6926a0381503bebc87cf7a2c40708633333ddbf69c1ff6323c9956f4390db939')
        docs = {doc['id']: doc for doc in json.loads(book.read_bytes())['documents']}
        self.assertEqual(set(docs), {f'STG-{n:02}' for n in range(1, 7)})
        questions = json.loads(cases.read_bytes())
        self.assertEqual(len(questions), 24)
        self.assertEqual(len({row['q'] for row in questions}), 24)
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
            for present, body in ((False, absent), (True, absent + ' ' + stated)):
                with self.subTest(question=question, body=body):
                    doc = dict(id='SHOP-2', section='Workshop', version='1', synthetic=True,
                               language='ar + en', title='Workshop', title_ar='الورشة')
                    doc['title_ar' if lang == 'ar' else 'title'] = heading
                    doc['text_' + lang] = body
                    # Retrieval can see both fields. Only the displayed language supplies evidence.
                    doc['text_' + other] = stated
                    doc['text'] = f"{doc['title']}\n{doc['text_en']}\n\n{doc['title_ar']}\n{doc['text_ar']}"
                    path.write_text(json.dumps(dict(name='Workshop', synthetic=True, documents=[doc])),
                                    encoding='utf-8')
                    engine = EvidenceEngine(EvidenceIndex(path))
                    self.assertTrue(engine.index.retrieve(question))
                    self.check_result(engine, question, lang, doc if present else None)

    def test_dimensions_belong_to_the_item_and_axis(self):
        for wrong in ('The safety stripe is 4 cm tall.', 'The safety stripe is on a board 4 cm wide.',
                      'The safety stripe is visible. The guide stripe must be 4 cm wide.',
                      'Use four safety stripes on every board.'):
            self.check_change('How wide should the safety stripe be?', 'Safety stripe',
                              wrong, 'The safety stripe must be 4 cm wide.')
        self.check_change('How tall should the letters on the sign be?', 'Sign letters',
                          'The letters are on a sign 50 cm tall.', 'The letters on the sign are 6 cm high.')
        self.check_change('How deep is the trench?', 'Trench',
                          'The trench is 5 feet long.', 'The depth of the trench is 5 feet.')
        self.check_change('How tall are the digits on the shelf label?', 'Shelf label',
                          'Place the digits on a shelf label 10 cm tall.', 'The digits must be 3 cm tall.')
        self.check_change('How high is the budget cap?', 'Budget cap',
                          'The budget cap is reviewed annually.', 'The budget cap is 1200 SAR.')

    def test_named_colors_belong_to_the_requested_object(self):
        for wrong in ('Use a yellow tag with the inspection seal.', 'Check the color of the inspection seal.',
                      'Use a red shipping seal. Store the inspection seal separately.'):
            self.check_change('What color inspection seal do I need?', 'Inspection seal',
                              wrong, 'Use a green inspection seal.')
        self.check_change('Which colour should the gate be?', 'Gate',
                          'Use a silver lock on the gate.', 'The gate must be silver.')

    def test_numbering_start_is_not_a_count_or_contact(self):
        for wrong in ('رقّم صناديق الشحن حسب الموقع. رقّم صناديق التخزين من ٤ إلى ٩.',
                      'رقّم صناديق الشحن حسب الموقع. رقم الهاتف ١٢٣٤.',
                      'رقّم صناديق الشحن بعد مرور ٣ أيام.'):
            self.check_change('من أي رقم نبدأ ترقيم صناديق الشحن؟', 'ترقيم صناديق الشحن',
                              wrong, 'يبدأ ترقيم صناديق الشحن من ٤.')
        self.check_change('ما رقم هاتف مكتب الشحن؟', 'مكتب الشحن',
                          'رقّم حقائب مكتب الشحن من 1000 إلى 2000.', 'رقم هاتف مكتب الشحن 4567.')

    def test_negation_and_named_colours(self):
        self.check_change('What colour should the warning lamp blink?', 'Warning lamp',
                          'The warning lamp is red. The switch blinks amber.',
                          'The warning lamp must blink amber.')
        self.check_change('What is the color of the storage bin?', 'Storage bin',
                          'Never use an orange storage bin.', 'The color of the storage bin is mauve.')
        self.check_change('ما لون غطاء المحرك؟', 'غطاء المحرك',
                          'اختر لون المقبض ثم افحص غطاء المحرك.', 'غطاء المحرك أزرق.')
        self.check_change('من أي رقم يبدأ ترقيم ملفات الطلاب؟', 'ملفات الطلاب',
                          'لا يبدأ ترقيم ملفات الطلاب من ١.', 'يبدأ ترقيم ملفات الطلاب بالرقم ٣.')

    def test_location_qualifies_the_action_and_attribute(self):
        self.check_change('How tall should the letters on the main sign be?', 'Main sign',
                          'Use 8 cm tall letters on the side sign.', 'Use 9 cm tall letters on the main sign.')
        self.check_change('Whose duty is it to pack the boxes in the loading bay?', 'Loading bay',
                          'The porter packs the boxes in the store.', 'The porter packs the boxes in the loading bay.')

    def test_multiword_and_plural_actors(self):
        for wrong in ('Always pack the samples.', 'The samples are packed by a machine.',
                      'The samples are packed by closing time.', 'The samples are packed by hand.',
                      'The samples must be packed by midnight.',
                      'The samples are packed by Friday.', 'The samples are packed by 9 am.'):
            self.check_change('Who packs the samples?', 'Sample packing', wrong,
                              'The lab assistants pack the samples.')
        self.check_change('مين يغيّر قفل البوابة؟', 'قفل البوابة',
                          'لا يغير الحارس قفل البوابة.', 'يغير مسؤول الأمن قفل البوابة.')

    def test_later_restrictions_preserve_the_required_action_or_value(self):
        self.check_change('Who wraps the jars?', 'Jar wrapping',
                          'The operators do not wrap the jars without gloves.',
                          'The operators wrap the jars without tape.')
        self.check_change('من يبدل بطارية الحاسوب؟', 'بطارية الحاسوب',
                          'لا يبدل مشرف المختبر بطارية الحاسوب بدون إذن.',
                          'يبدل مشرف المختبر بطارية الحاسوب بدون أدوات.')
        self.check_change('How wide is the safety stripe?', 'Safety stripe',
                          'The safety stripe must be no more than 2 mm thick.',
                          'The safety stripe must be no more than 5 cm wide.')
        self.check_change('What colour should the cover be?', 'Cover',
                          'Do not use a white cover without stripes.',
                          'The cover should be blue without stripes.')

    def test_actor_action_and_object_must_agree(self):
        for wrong in ('The operator inspects the glass panels. Wrap the glass panels.',
                      'The glass panels are wrapped before delivery.',
                      'The operator wraps the wood panels and inspects the glass panels.',
                      'Do not wrap the glass panels.'):
            self.check_change('Whose job is it to wrap the glass panels?', 'Glass panels',
                              wrong, 'The technician wraps the glass panels.')
        self.check_change('Whose responsibility is it to stamp the forms?', 'Forms',
                          'Stamp the forms at the counter.', 'The forms are stamped by the clerk.')
        self.check_change('Who seals the packages?', 'Packages',
                          'Put all sealed packages on the shelf.', 'The clerk seals the packages.')
        self.check_change('Who changes the label?', 'Storage label',
                          'Read the label on the locker.', 'The inspector changes the label.')
        for wrong in ('بدّل فلتر الهواء كل أسبوع.', 'يبدّل الفني فلتر الزيت ويفحص فلتر الهواء.',
                      'يُبدّل فلتر الهواء كل أسبوع.', 'يراقب المشرف فلتر الهواء.'):
            self.check_change('مين يبدّل فلتر الهواء؟', 'فلتر الهواء',
                              wrong, 'يبدّل الفني فلتر الهواء.')
        self.check_change('من يستبدل قفل الخزانة؟', 'قفل الخزانة',
                          'استبدل قفل الخزانة عند الحاجة.', 'المشرف يستبدل قفل الخزانة.')
