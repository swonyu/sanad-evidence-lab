"""Small, inspectable vocabulary for comparing requested and stated policy facts.

Raw fusion uses the original tokens. Hybrid title preference and detail
checks share subject vocabulary. A concept is never a document ID or a claim of entailment.
"""
from __future__ import annotations

import re
from collections.abc import Collection
from decimal import Decimal

from .quantities import arabic_duals, count_target
from .text import WORDS, normalize

# Query expansion uses related forms in the same language. Each entry maps
# one term to one alternative, never to the text or ID of a specific policy.
_REWRITES = {
    'missing': 'lost', 'misplaced': 'lost', 'laptop': 'device', 'phone': 'device',
    'mobile': 'device', 'tablet': 'device', 'notify': 'report', 'alert': 'report',
    'tell': 'report', 'theft': 'stolen', 'trip': 'travel', 'trips': 'travel',
    'hire': 'joiner', 'reactivate': 'restore', 'vendor': 'supplier', 'chat': 'transcript', 'course': 'courses',
    'جوال': 'جهاز', 'جوالي': 'جهاز', 'هاتف': 'جهاز', 'ضياع': 'فقدان', 'اختفي': 'فقدان', 'انسرق': 'سرقته',
    'رحله': 'سفر', 'رحلات': 'سفر', 'داخليه': 'محلي', 'يعوضوني': 'تعويض',
    'اوراق': 'مستندات', 'وثائق': 'مستندات', 'عرض': 'عرضي', 'سعر': 'اسعار',
    'لتسجيل': 'تسجيل', 'موديل': 'طراز',
    'registering': 'registration', 'parcel': 'shipment',
    'يرجعه': 'يعيد', 'يرجع': 'يعيد', 'اسلم': 'تسليم', 'احجز': 'حجز',
    'يتاكد': 'يتحقق', 'مخطط': 'مخططه', 'عهده': 'معدات',
    'بنشتري': 'مشتريات', 'بشتري': 'مشتريات', 'نشتري': 'مشتريات', 'اشتري': 'مشتريات',
    'مصاريف': 'مصروفات',
    'مديري': 'مدير', 'ترقيه': 'ترقيات', 'للترقيه': 'ترقيات',
}

_TIME_OFF = re.compile(r'\b(?:time|days?|weeks?|months?) off\b')
LEAVE_AT = re.compile(r'\bwhere (?:can|do|should|must|may|will) (?:i|we|you|they) leave\b')


# Only complete, supported riyal amounts are interpreted. Do not read a
# prefix of a longer number as the full amount at an approval threshold.
RIYAL = re.compile(r'\b(?:(?:saudi )?riyals?|sar|(?:بال)?ريالا?|ريالات)\b')
# Avoid converting only the last word of a longer phrase like خمسين ألف.
_MULTIPLIER = re.compile(
    r'\bب?(?:\d+(?:[.٫]\d+)?|(?:عشر|ثلاث|اربع|خمس|ست|سبع|ثمان|تسع)(?:ه|ين|ون)?|'
    r'\w*م(?:اي|ي|ائ|ئ)ه|مئت(?:ين|ان))\s+$')
_UNITS = {'ثلاث': 3, 'اربع': 4, 'خمس': 5, 'ست': 6, 'سبع': 7, 'ثمان': 8, 'تسع': 9}
_UNIT_WORD = '|'.join(_UNITS)
_SPOKEN_RIYALS = re.compile(
    rf'\bب?(الف|الفين|الفان|({_UNIT_WORD})ه? الاف)'
    rf'(?:\s+و\s*((?:({_UNIT_WORD})\s*)?م(?:اي|ي|ائ|ئ)ه))?(?=\s+ريال(?:ا|ات)?\b)')


def numeric_form(text: str) -> str:
    """Compare Arabic and Latin digits, including grouped thousands."""
    def amount(match: re.Match) -> str:
        if match[1] == 'الف' and _MULTIPLIER.search(text[:match.start()]):
            return match[0]
        thousands = _UNITS[match[2]] if match[2] else (1 if match[1] == 'الف' else 2)
        hundreds = _UNITS.get(match[4], 1) if match[3] else 0
        return str(thousands * 1000 + hundreds * 100)

    text = _SPOKEN_RIYALS.sub(amount, text)
    text = re.sub(r'(?<=\d)[,٬](?=\d{3}(?:\D|$|[,٬]))', '', text)
    return ''.join(str(int(ch)) if ch.isdecimal() else ch for ch in text)


_NUMBER = re.compile(r'\b\d+(?:[.٫]\d+)?\b')
_SCALE = re.compile(
    r'\b(?:thousands?|millions?|billions?|ب?(?:الف(?:ا|ين|ان)?|الاف|ملايين|مليون\w*))\b|(?<=\d)\s*[km]\b')


_UNIT_PRICE = re.compile(
    r'\b(?:each|apiece|per|unit price|unit cost|لكل|للوحده|للقطعه|للحبه|'
    r'سعر (?:ال)?(?:وحده|قطعه|حبه)|الواحده?|ريالا? لل(?!طلب\b|شراء\b)\w+)\b')
_TOTAL = re.compile(
    r'\b(?:(?:order |purchase |grand )?total(?: price| cost)?(?: is| of)?|'
    r'(?:ال|ب|و|وال)?اجمالي(?: (?:ال)?(?:طلب|شراء|مبلغ))?)\s*[:=]?\s*'
    r'(?:sar\s*|(?=\d+(?:[.٫]\d+)?\s*(?:riyals?|ريالا?)\b))(\d+(?:[.٫]\d+)?)\b')


def approval_amounts(text: str) -> list[Decimal] | None:
    """Ignore item counts beside a stated price. None means an unreadable price."""
    text = re.sub(r'\bب(?=\d)', '', numeric_form(text))
    text = re.sub(r'\bsar(?=\d)|(?<=\d)(?:sar|ريال)\b', r' \g<0> ', text)
    if _SCALE.search(text):
        return None
    # A unit price alone does not establish an order total. Never multiply
    # by an item count or assume that discounts and taxes are zero.
    if _UNIT_PRICE.search(text):
        totals = list(_TOTAL.finditer(text))
        if len(totals) != 1 or re.match(r'\s*(?:riyals?|ريالا?)?\s*' + _UNIT_PRICE.pattern,
                                       text[totals[0].end():]):
            return None
        return [Decimal(totals[0][1].replace('٫', '.'))]
    currencies = list(RIYAL.finditer(text))
    numbers = list(_NUMBER.finditer(text))
    if currencies:
        if len(currencies) != 1:
            return None
        currency = currencies[0]
        before = len(text[:currency.start()].rstrip())
        after = len(text) - len(text[currency.end():].lstrip())
        numbers = [n for n in numbers if n.end() == before or n.start() == after]
        if len(numbers) != 1:
            return None
    return [Decimal(n[0].replace('٫', '.')) for n in numbers]


def period_forms(terms: set[str]) -> set[str]:
    """Recognize Arabic rate periods introduced by an attached ل."""
    return {'ل' + t for t in terms & {'ليله', 'يوم', 'اسبوع', 'شهر', 'سنه', 'ساعه'}}


def alternatives(query: str, terms: set[str], vocabulary: Collection[str]) -> set[str]:
    """Use only rewrites present in this index. Keep literal coverage separate."""
    choices = {_REWRITES.get(t, t) for t in terms}
    # Only strip attached particles from known words in the index.
    choices.update(t[len(prefix):] for t in terms for prefix in ('بال', 'وال', 'لل')
                   if t.startswith(prefix) and t[len(prefix):] in _WORDS)
    choices.update(period_forms(terms))
    noun = count_target(query)
    if noun and not noun.isascii():
        choices.update(arabic_duals(noun))
    if re.search(r'\bمهمه عمل\b', query):
        choices.add('سفر')
    if _TIME_OFF.search(query):
        choices.add('leave')
    choices.update(t for t in WORDS.findall(numeric_form(query)) if t.isdecimal())
    return {t for t in choices - terms if t in vocabulary}


# The same concepts are checked in the query and in the displayed language.
# Subjects can be introduced in a heading. Details need evidence in the body.
SUBJECTS = {
    'access': 'access وصول',
    'warehouse': 'warehouse مستودع',
    'purchase': 'purchase purchases شراء مشتريات',
    'device': 'device devices laptop laptops tablet جوال جوالي جهاز جهازي حاسوب حاسوبا اجهزة لابتوب لابتوبي',
    'agreement': 'agreement agreements contract contracts اتفاقية اتفاقيات',
    'suspended': 'suspended locked موقوف موقوفة مقفل',
    'session': 'session sessions جلسة جلسات',
    'incident': 'incident incidents حادث بلاغ',
    'compensation': 'compensation compensate compensating تعويض',
    'identity': 'identity هوية هويتي',
    'shoes': 'shoe shoes footwear أحذية حذاء',
    'receipt': 'receipt receipts إيصال إيصالات',
    'return': 'return returns refund refunds استرجاع',
    'remote': 'remote remotely',
    'registration': 'register registration تسجيل',
    'learning': 'learning training تعلم تعلمك',
    'meeting': 'meeting meetings اجتماع اجتماعات',
    'vendor': 'supplier suppliers vendor vendors مورد موردين',
    'invoice': 'invoice invoices فاتورة فواتير',
    'course': 'course courses دورة دورات',
    'equipment': 'equipment معدات عهدة',
    'expense': 'expense expenses مصروف مصروفات مصاريف',
    'shipment': 'shipment shipments parcel parcels شحنة شحنات',
    'visitor': 'visitor visitors زائر زوار',
    'leave': 'leave vacation إجازة إجازتي',
    'hotel': 'hotel hotels lodging accommodation فندق فنادق',
    'complaint': 'complaint complaints شكوى شكاوى',
    'password': 'password passwords مرور',
    'quote': 'quote quotes quotation quotations عرض عرضي عروض عرضين',
    'transcript': 'transcript transcripts chat chats محادثة محادثات',
    'account': 'account accounts حساب حسابي حسابا',
    'hold': 'hold holds تعليق',
    'travel': 'travel trip trips سفر رحلة رحلات',
    'onboarding': 'onboard onboarding',
}
DETAILS = {
    'reschedule': 'reschedule rescheduling postpone amend adjustment تعديل أعدل أغير تغيير تأجيل أؤجل',
    'mac': 'mac macos macbook ماك',
    'apple': 'apple آبل',
    'pc': 'pc',
    'platform': 'os',
    'windows': 'windows ويندوز',
    'linux': 'linux لينكس',
    'upgrade': 'upgrade upgrades ترقية ترقيات',
    'meal': 'meal meals food طعام أكل وجبة وجبات',
    'breakfast': 'breakfast إفطار فطور',
    'weekend': 'weekend weekends',
    'parking': 'parking مواقف موقف',
    'transport': 'transport transit taxi transportation تنقل مواصلات',
    'app': 'app apps تطبيق تطبيقات',
    'elevator': 'lift elevator مصعد مصاعد',
    'key': 'key keys مفتاح مفاتيح',
    'passport': 'passport passports جواز',
    'biometrics': 'biometric biometrics حيوية',
    'pdf': 'pdf',
    'discount': 'discount discounts خصومات',
    'badge': 'badge badges بطاقة بطاقات',
    'fingerprint': 'fingerprint fingerprints بصمة بصمات',
    'certificate': 'certificate certificates شهادة شهادات',
    'model': 'model models موديل طراز',
    'brand': 'brand brands ماركة',
    'holiday': 'holiday holidays عطلة عطل',
    'abroad': 'abroad overseas',
    'preferred': 'preferred recommended preference مفضلة مفضل',
    'unused': 'unused unspent',
    'carry': 'rollover carry carryover ترحيل أرحل ترحل تتراكم',
    'portal': 'portal portals بوابة',
    'encrypt': 'encrypt encrypts encrypted encryption تشفير مشفرة تشفر',
    'photograph': 'photograph photographs photography filming تصوير',
    'lend': 'lend lends loan loans borrow borrowed loaned استعارة إعارة يعير تعير يستعير استعير',
    'cancel': 'cancel cancels cancellation withdraw revoke revokes revoked revocation إلغاء ألغي يلغي سحب',
    'retry': 'redeliver redelivery retry retries again مجددا',
    'upload': 'upload uploads uploaded',
}
_WORDS = {normalize(w): name for group in (SUBJECTS, DETAILS)
          for name, words in group.items() for w in words.split()}


def concepts(text: str) -> set[str]:
    result = set()
    # In a destination question "leave" is a verb, not a type of absence.
    text = LEAVE_AT.sub('drop off', text)
    # An expense bill can mean a receipt. Keep other invoices distinct.
    if re.search(r'\b(?:ال)?ايصال\b', text) and not re.search(r'\b(?:ال)?مورد\w*\b', text):
        text = re.sub(r'\bفاتوره (?:ال)?مصروف\b', 'ايصال مصروف', text)
    for word in WORDS.findall(text):
        # Remove clitics only if the remainder belongs to this vocabulary.
        for prefix in ('', 'ال', 'لل', 'بال', 'وال', 'ل', 'و', 'ب'):
            if not word.startswith(prefix):
                continue
            noun = word[len(prefix):]
            key = _WORDS.get(noun)
            if not key and noun.endswith(('تين', 'تان')):
                key = _WORDS.get(noun[:-3] + 'ه')
            if key:
                result.add(key)
                break
    if 'complaint' in result and re.search(
            r'\b(?:cash|money|payout|monetary|مبلغ|نقدي)\b', text):
        result.add('compensation')
    if re.search(r'\b(?:active |current )?(?:sign[- ]ins|logins)\b', text):
        result.add('session')
    if re.search(r'\bمهمه عمل\b', text):
        result.add('travel')
    if re.search(r'\b(?:operating systems?|نظام التشغيل)\b', text):
        result.add('platform')
    if _TIME_OFF.search(text):
        result.add('leave')
    if (re.search(r'\b(?:sign(?:ed|ing|atures?)?|(?:ال)?توقيع(?:ات)?|[ايتن]وقع)\b', text)
            and re.search(r'\b(?:(?:digital|electronic)(?:ally)?|online|اونلاين|عبر الانترنت|(?:ال)?(?:الكتروني|رقمي)[ها]?)\b', text)):
        result.add('electronic_signature')
    # A restored account regains access. Keep the account status separate
    # so a personal email account is not evidence for a suspension.
    if 'account' in result and re.search(r'\b(?:restore|recover|recovery|reactivate|استعاده|يعيد)\b', text):
        result.add('access')
    if re.search(r'\bsign(?:s|ed|ing)? in\b', text):
        result.add('registration')
    if re.search(r'\bphone\b', text) and not re.search(r'\b(?:number|telephone|call|extension)\b', text):
        result.add('device')
    if re.search(r'\b(?:photo id|photo identification|هويه مصوره)\b', text):
        result.add('photo_id')
    if re.search(r'\bعن بعد\b', text):
        result.update(('remote', 'access'))
    if re.search(r'\bغير (?:ال)?(?:مستخدمه|مستعمله)\b', text):
        result.add('unused')
    if re.search(r'\b(?:اجازه رسميه|العطل الرسميه)\b', text):
        result.add('holiday')
    if re.search(r'\b(?:outside (?:the )?(?:country|kingdom)|خارج (?:ال)?(?:بلاد|بلد|مملكه))\b', text):
        result.add('abroad')
    if re.search(r'\b(?:مره (?:ثانيه|اخري)|اعاده (?:ال)?(?:محاوله|تسليم))\b', text):
        result.add('retry')
    if re.search(r'\b(?:replace|replacements?|استبدال)\b', text):
        result.add('replacement')
    return result


def subjects(text: str) -> set[str]:
    """Return the policy subjects in normalized text without inferring support."""
    return concepts(text) & SUBJECTS.keys()
