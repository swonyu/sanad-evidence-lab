"""Small, inspectable vocabulary for comparing requested and stated policy facts.

The raw rankers use the original tokens. These rules belong to the hybrid
decision only. A concept is never a document ID or a claim of entailment.
"""
from __future__ import annotations

import re
from collections.abc import Collection
from decimal import Decimal

from .retrieval import WORDS, normalize

# Query expansion uses related forms in the same language. Each entry maps
# one term to one alternative, never to the text or ID of a specific policy.
_REWRITES = {
    'missing': 'lost', 'misplaced': 'lost', 'laptop': 'device', 'phone': 'device',
    'mobile': 'device', 'tablet': 'device', 'notify': 'report', 'alert': 'report',
    'tell': 'report', 'theft': 'stolen', 'trip': 'travel', 'trips': 'travel',
    'hire': 'joiner', 'reactivate': 'restore', 'vendor': 'supplier', 'chat': 'transcript',
    'جوال': 'جهاز', 'جوالي': 'جهاز', 'هاتف': 'جهاز', 'ضياع': 'فقدان', 'اختفي': 'فقدان', 'انسرق': 'سرقته',
    'رحله': 'سفر', 'رحلات': 'سفر', 'داخليه': 'محلي', 'يعوضوني': 'تعويض',
    'اوراق': 'مستندات', 'وثائق': 'مستندات', 'عرض': 'عرضي', 'سعر': 'اسعار',
    'لتسجيل': 'تسجيل', 'موديل': 'طراز',
}


def numeric_form(text: str) -> str:
    """Compare Arabic and Latin digits, including grouped thousands."""
    text = re.sub(r'(?<=\d)[,٬](?=\d{3}(?:\D|$|[,٬]))', '', text)
    return ''.join(str(int(ch)) if ch.isdecimal() else ch for ch in text)


def alternatives(query: str, terms: set[str], vocabulary: Collection[str]) -> set[str]:
    """Use only rewrites present in this index. Keep literal coverage separate."""
    choices = {_REWRITES.get(t, t) for t in terms}
    choices.update(t for t in WORDS.findall(numeric_form(query)) if t.isdecimal())
    return {t for t in choices - terms if t in vocabulary}


# The same concepts are checked in the query and in the displayed language.
# Subjects can be introduced in a heading. Details need evidence in the body.
_SUBJECTS = {
    'access': 'access وصول',
    'warehouse': 'warehouse مستودع',
    'purchase': 'purchase purchases شراء مشتريات',
    'device': 'device devices laptop laptops tablet جوال جوالي جهاز جهازي حاسوبا اجهزة',
    'agreement': 'agreement agreements contract contracts اتفاقية اتفاقيات',
    'suspended': 'suspended locked موقوف موقوفة مقفل',
    'session': 'session sessions جلسة جلسات',
    'incident': 'incident incidents حادث بلاغ',
    'compensation': 'compensation تعويض',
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
    'equipment': 'equipment معدات',
    'expense': 'expense expenses مصروف مصروفات',
    'shipment': 'shipment shipments شحنة شحنات',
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
_DETAILS = {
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
_WORDS = {normalize(w): name for group in (_SUBJECTS, _DETAILS)
          for name, words in group.items() for w in words.split()}


def concepts(text: str) -> set[str]:
    result = set()
    for word in WORDS.findall(text):
        # Remove clitics only if the remainder belongs to this vocabulary.
        for prefix in ('', 'ال', 'لل', 'بال', 'وال', 'ل', 'و', 'ب'):
            if word.startswith(prefix) and (key := _WORDS.get(word[len(prefix):])):
                result.add(key)
                break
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
    return result


def subject_gap(query: str, title: str, text: str, clauses: list[str]) -> str | None:
    """A requested condition must be stated, not implied by the title."""
    asked = concepts(query)
    if (asked & _SUBJECTS.keys()) - concepts(title + ' ' + text):
        return 'missing_subject'
    # Some objects appear in general requests for a policy list. Others
    # identify a specific action, e.g. lending shoes or uploading a form.
    required = asked & (_DETAILS.keys() | {'photo_id'})
    if required:
        present = [concepts(c) for c in clauses]
        for detail in required:
            scope = asked & _SUBJECTS.keys()
            if detail in {'lend', 'upload', 'fingerprint', 'badge', 'key', 'photo_id', 'weekend'}:
                if not any(detail in facts and (not scope or scope & facts) for facts in present):
                    return 'missing_qualifier'
            elif not any(detail in facts and (not scope or not (facts & _SUBJECTS.keys())
                                              or scope & facts) for facts in present):
                return 'missing_qualifier'
    # Leave categories change the entitlement. Require the actual type.
    kind = re.search(
        r'\b(?:bereavement|paternity|maternity|parental|adoption|sick|study|marriage|unpaid|medical|personal) leave\b|'
        r'\b(?:ال)?اجازه (?:ال)?(?:امومه|ابوه|تبني|مرضيه|زواج|وفاه|دراسيه)\b', query)
    if kind and kind[0] not in text:
        return 'unknown_qualifier'
    return None


_ROLE_QUESTION = re.compile(
    r'\b(?:who|whose|which (?:team|department|office|role)|مين|من (?:ي\w+|له|المسؤول)|اي (?:قسم|فريق|جهه))\b')
_APPROVAL = re.compile(
    r'\b(?:approv(?:e|es|al|er|ing)|authori[sz](?:e|es|ation)|(?:ال)?(?:اعتماد|موافقه)|يوافق|يعتمد)\b')
_APPROVER = re.compile(
    r"\b(?:approval (?:from|by)|approved by|\w+[’']s approval|"
    r'(?:manager|officer|supervisor|director|security|finance|procurement|hr|it|team|department) approval|'
    r'\w+ (?:(?:must|can|may|will) )?(?:approves?|authori[sz]es?)|'
    r'(?:موافقه|اعتماد) (?:من )?(?:ال\w+|مدير|رئيس|مشرف|مسؤول|فريق|قسم|اداره)|'
    r'(?:يعتمد|يوافق|تعتمد|توافق) \w+)\b')
_ISSUE = re.compile(
    r'\b(?:issue[sd]?|issuance|distribute[sd]?|supply|supplies|provide[sd]?|'
    r'يسلم|يصرف|يوزع|يوفر|صرف|توزيع|توفير)\b')
_PREPARE = re.compile(r'\b(?:prepar(?:e|es|ed)|provision(?:s|ed)?|يجهز|تجهز|تجهيز)\b')
_VERIFY = re.compile(
    r'\b(?:check(?:s|ed)?|verif(?:y|ies|ied|ication)|يتحقق|تتحقق|التحقق|يدقق|تدقق)\b')
_INDEPENDENT = re.compile(r'\b(?:independent(?:ly)?|مستقل[ها]?)\b')
_CONTACT_ADDRESS = re.compile(
    r'\b(?:e-?mail address|(?:what|which) (?:is )?(?:the )?e-?mail|(?:ال)?ايميل|عنوان (?:ال)?بريد)\b')
_LOCATION = re.compile(r'\b(?:where|اين|وين|location|region|موقع|مكان)\b')
_DESTINATION = re.compile(
    r'\b(?:at|to|in|on|via|through|using|portal|office|server|'
    r'في|عبر|الي|علي|مكتب|بوابه|خادم)\b|@|https?://')
_CLOCK = re.compile(
    r'\b(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?|'
    r'(?:ال)?(?:ثوان|دقيقه|دقائق|ساعه|ساعتين|ساعات|يوما?|ايام|اسبوع|اسابيع|شهرا?|اشهر|سنه|سنوات))\b')
# Timing is meaningful only for the event that owns it. For instance a
# review mentioned after a reporting instruction may have its own deadline.
_EVENTS = (
    r'review(?:s|ed|ing)?|(?:ال)?مراجعه',
    r'pay(?:s|ment|ments)?|paid|(?:ال)?(?:دفع|سداد|تسديد)\w*|ل?تسديد\w*',
    r'(?:re)?deliver(?:y|ies|ed|ing)?|(?:ال)?تسليم',
    r'renew(?:s|al|ed|ing)?|(?:ال|ل)?تجديد\w*',
    r'repl(?:ace|acement)|(?:ال)?استبدال',
    r'restor(?:e|ation)|recover(?:y)?|(?:ال)?استعاده',
    r'repl(?:y|ies)|respond|response|acknowledg\w+|(?:ال)?رد|اكد|تحديث\w*',
    r'expir(?:e|es|y|ation)|تنتهي|انتهاء|صلاحيه',
)
_TIMED_EVENTS = tuple(re.compile(rf'\b(?:{event})\b') for event in _EVENTS)
_DURATION_QUERY = re.compile(
    r'\b(?:how (?:long|soon|quickly|early|far)|duration|period|deadline|longest|notice|length of|'
    r'(?:ال)?(?:مده|مهله)|يستغرق|تستغرق|(?:و|ب)?كم (?:من )?(?:ال)?وقت)\b')
_ADVANCE = re.compile(
    r'\b(?:in advance|ahead|early|lead time|how (?:long|many \w+) before|مسبقا|'
    r'(?:و)?قبل\b.{0,60}\b(?:اطلب|اقدم|ارفع|طلب|تقديم|ابلغ|نقدم)|'
    r'(?:اطلب|اقدم|ارفع|طلب|تقديم|ابلغ|نقدم)\b.{0,60}\bقبل)\b')
_BEFORE = re.compile(r'\b(?:before|prior|notice|in advance|ahead|قبل|مسبقا)\b')


def requested_duration(query: str) -> bool:
    """Separate asking for time from mentioning time as background."""
    return bool(_DURATION_QUERY.search(query) or re.search(
        r'\b(?:time (?:limit|frame)|response time|how much (?:\w+ )?time|what time|[وب]?كم (?:عندي|عندنا|لدي) وقت|متي (?:\w+ )?(?:ال)?وقت|'
        r'(?:ال)?وقت (?:ال)?(?:مسموح|متاح|لازم)|(?:و|ب)?كم (?:عدد )?(?:ال)?(?:ساعه|يوما?|دقيقه))\b', query))


def _applicable_limit(query: str, clause: str) -> bool:
    """Check that an approver named for a lower tier also covers this amount."""
    def amount_and_side(text: str) -> tuple[Decimal | None, str | None]:
        text = numeric_form(text)
        match = re.search(r'\b\d+(?:[.٫]\d+)?\b', text)
        if not match:
            return None, None
        side = None
        if re.search(r'\b(?:below|under|less than|fewer than|(?:ال)?اقل من|دون)\b', text):
            side = 'below'
        elif re.search(r'\b(?:above|over|or more|at least|and up|(?:او )?اكثر|فما فوق)\b', text):
            side = 'above'
        return Decimal(match[0].replace('٫', '.')), side

    amount, side = amount_and_side(query)
    limit, tier = amount_and_side(clause)
    if amount is None or limit is None or not tier:
        return True
    if side:
        return side == tier and (amount <= limit if tier == 'below' else amount >= limit)
    return amount < limit if tier == 'below' else amount >= limit


def _time_gap(query: str, clauses: list[str], scope: set[str]) -> str | None:
    """Keep processing times apart from validity and advance notice."""
    elapsed = requested_duration(query) or bool(_CLOCK.search(query) and re.search(
        r'\b(?:how many|[وب]?كم|عدد)\b', query))
    asks_when = re.search(r'(?:^|\band )\s*(?:when|متي)\b', query) and not _ROLE_QUESTION.search(query)
    if not elapsed and not asks_when:
        return None
    timed = [c for c in clauses if _CLOCK.search(c) or re.search(
        r'\b(?:within|immediately|فورا|مباشره|خلال|بحلول|\d+(?:th|st|nd|rd))\b', c)]
    if elapsed and not timed:
        return 'missing_duration'
    for event in _TIMED_EVENTS:
        if event.search(query) and not any(event.search(c) for c in timed):
            return 'missing_action'
    if elapsed and scope and not any(scope & concepts(c) for c in timed):
        return 'unrelated_duration'
    # A time after approval describes the next step, not the approval.
    timed_request = re.sub(
        r'\b(?:after|following|once|بعد) (?:the |ال)?(?:approval|موافقه|اعتماد)\b', '', query)
    if elapsed and _APPROVAL.search(timed_request) and not any(
            _APPROVAL.search(c) and (not scope or concepts(c) & scope) for c in timed):
        return 'missing_action'
    renewal = re.search(r'\b(?:renew(?:al|ing)?|(?:ال)?تجديد)\b', query)
    if _ADVANCE.search(query):
        notice = [c for c in timed if _BEFORE.search(c)]
        if not notice or (renewal and not any(re.search(r'renew|تجديد', c) for c in notice)):
            return 'missing_notice'
    # "Unless renewed" qualifies an expiry. It supplies neither a
    # renewal processing time nor a date for submitting a renewal.
    if renewal and not re.search(
            r'\b(?:lasts?|valid(?:ity)?|expire\w*|before renewal|يستمر|تنتهي|انتهاء|قبل التجديد)\b', query):
        stated = [re.split(r'\b(?:unless|ما لم)\b', c)[0] for c in timed]
        if not any(re.search(r'renew|تجديد', c) for c in stated):
            return 'missing_action'
    return None


def clause_gap(query: str, clauses: list[str]) -> str | None:
    """Keep requested actors, destinations and time units with their actions."""
    scope = concepts(query) & _SUBJECTS.keys()
    if _CONTACT_ADDRESS.search(query):
        # An address for a different recipient in the same policy is insufficient.
        recipient = re.search(r'\b(?:ask|contact|reach|email(?! address)) (?:the )?(\w+)(?: (\w+))?', query)
        destination = set(recipient.groups()) if recipient else set()
        destination -= {None, 'my', 'to', 'for', 'about', 'address', 'should', 'do'}
        if not any('@' in c and (not destination or destination.intersection(WORDS.findall(c))) for c in clauses):
            return 'missing_field'
    if _ROLE_QUESTION.search(query) and (issue := _ISSUE.search(query)):
        # Check the object of the verb. A common recipient or location cannot
        # establish which item was supplied.
        direct = re.split(r'\b(?:to|for|at|in|الي|في)\b', query[issue.end():], maxsplit=1)[0]
        objects = (concepts(direct) & _SUBJECTS.keys()) or scope
        issuer = re.compile(r'\b(?:\w+ (?:issues|distributes|provides|supplies)|'
                            r'(?:issued|provided|distributed|supplied) by|(?:يصرف|يوفر|يوزع|يسلم) \w+)\b')
        if not any(issuer.search(c) and (not objects or concepts(c) & objects) for c in clauses):
            return 'missing_issuer'
    if _ROLE_QUESTION.search(query) and _APPROVAL.search(query):
        if not any(_APPROVER.search(c) and (not scope or concepts(c) & scope)
                   and _applicable_limit(query, c) for c in clauses):
            return 'missing_approver'
    if _ROLE_QUESTION.search(query) and _PREPARE.search(query) and not any(_PREPARE.search(c) for c in clauses):
        return 'missing_action'
    if _ROLE_QUESTION.search(query) and _VERIFY.search(query):
        if not any(_VERIFY.search(c) and (not _INDEPENDENT.search(query) or _INDEPENDENT.search(c))
                   for c in clauses):
            return 'missing_verifier'
    if _LOCATION.search(query):
        # A recipient can be a location for a report. Storage and submission
        # requests also need the actual operation and a destination.
        for action in (r'\b(?:stor(?:e|ed|age)|host(?:ed)?|(?:ال)?(?:تخزين|مخزنه)|تخزن|نخزن)\b',
                       r'\b(?:upload(?:ed)?|submit(?:ted|ting)?|(?:ال)?رفع|[اني]رفع)\b'):
            if re.search(action, query) and not any(
                    re.search(action, c) and _DESTINATION.search(c) and (not scope or concepts(c) & scope)
                    for c in clauses):
                return 'missing_location'
    if re.search(r"\b(?:what(?: is|['’]s) (?:the )?(?:\w+ ){0,2}budget|annual budget|ميزانيه (?:ال)?سنويه)\b", query):
        if not any(re.search(r'\b(?:budget|(?:ال)?ميزانيه)\b', c) and re.search(r'\d', c)
                   and (not scope or concepts(c) & scope) for c in clauses):
            return 'missing_amount'
    if re.search(r'\b(?:rate|amount|how much|كم|بدل)\b', query):
        cost = concepts(query) & {'meal', 'breakfast', 'hotel', 'transport', 'parking'}
        if cost and not any(cost & concepts(c) and re.search(r'\d|free|مجانا', c) for c in clauses):
            return 'missing_amount'
    return _time_gap(query, clauses, scope)
