"""Match requested subjects, actions, actors and deadlines to the displayed policy."""
from __future__ import annotations

import re

from .quantities import UNIT as _CLOCK
from .quantities import asks_width, count_target
from .text import WORDS, normalize
from .vocabulary import DETAILS, LEAVE_AT, RIYAL, SUBJECTS, approval_amounts, concepts, subjects
from .vocabulary import alternatives as alternatives

# A completed event before a direct question can provide useful context,
# but its verb need not be the one whose duration the person is asking for.
_DIRECT_ASK = re.compile(
    r'[.!,،:؛;]\s+(?=(?:how|what|which|where|when|who|whose|can|do|does|is|are|'
    r'كم|وش|ايش|هل|متي|وين|اين|كيف|اي|مين|لمين|من المسؤول|ما (?:هو|هي|ال\w+))\b)')


def question_focus(query: str) -> str:
    """Keep compound questions whole. Split a statement from a following question."""
    boundary = _DIRECT_ASK.search(query)
    if not boundary or re.search(r'[?؟]|^(?:how|what|who|which|when|كم|متي|هل|وش)\b', query[:boundary.start()]):
        return query
    return query[boundary.end():]


def _context_subjects(query: str) -> set[str]:
    """Recognize a setting, affiliation or completed step in the introductory text."""
    focus = question_focus(query)
    if focus == query:
        return set()
    background = query[:-len(focus)]
    incidental = set()
    setting = re.search(r'\b(?:(?:in|at|for|near) (?:(?:my|the|our|a) )?warehouse|'
                        r'(?:في |عند )المستودع|للمستودع)\b', background)
    if setting and not (subjects(query) & {'access', 'visitor', 'shoes'}):
        incidental.add('warehouse')
    if re.search(r"\b(?:vendor|supplier)(?:['’]s)? (?:representative|employee|agent)\b", background):
        incidental.add('vendor')
    if re.search(r'\b(?:اكتمل\w*|اكمل\w*|انته\w*|completed?|finished)\b.{0,30}\b(?:التسجيل|تسجيل|registration)\b', background):
        incidental.add('registration')
    return incidental - subjects(focus)


_PLATFORMS = {'mac', 'windows', 'linux', 'platform', 'pc', 'apple'}
# A small vocabulary for explicit booking routes only, never a rate table.
_LOCAL_ENDPOINTS = set(
    'الرياض جده مكه المدينه الدمام الخبر ابها الطائف تبوك بريده حائل جازان نجران '
    'riyadh jeddah makkah madinah dammam khobar abha taif tabuk buraydah hail jazan najran'.split())
_ROUTE = re.compile(r'\b(?:from|من) (\w+) (?:(?:to|الي) |ل)(\w+)\b')
_BOOKING = re.compile(r'\b(?:book\w*|احجز|الحجز|حجز)\b')


def domestic_booking(query: str) -> bool:
    """Recognize both endpoints of one explicit route in a booking question."""
    route = _ROUTE.search(query)
    if not route or not _BOOKING.search(query):
        return False
    start, end = route.groups()
    # Attached ل replaces the first letter of the definite article in للدمام.
    if end.startswith('ل') and 'ا' + end in _LOCAL_ENDPOINTS:
        end = 'ا' + end
    return start in _LOCAL_ENDPOINTS and end in _LOCAL_ENDPOINTS


def subject_gap(query: str, title: str, text: str, clauses: list[str]) -> str | None:
    """A requested condition must be stated, not implied by the title."""
    asked = concepts(query)
    needed = asked & SUBJECTS.keys()
    if needed & {'hotel', 'travel'} and re.search(r'\b(?:domestic|المحلي)\b', text):
        if (_ROUTE.search(query) and not domestic_booking(query)) or re.search(
                r'\b(?:international|(?:ال)?دولي\w*|خارج المملكه)\b', query):
            return 'unknown_qualifier'
    # Never remove the only subject, or a subject explicitly in the question.
    specific = needed - _context_subjects(query)
    if drop := LEAVE_AT.search(query):
        # A heading can name the type of object. Its head noun must also
        # occur in the instruction that supplies the place to leave it.
        item = _object_words(query[drop.end():])
        words = set(WORDS.findall(title + ' ' + ' '.join(clauses)))
        if not set(item) <= words or not any(_drop_destination(item, c) for c in clauses):
            return 'missing_location'
        specific.discard('return')
        needed.discard('return')
    if (specific or needed) - subjects(title + ' ' + text):
        return 'missing_subject'
    # Some objects appear in general requests for a policy list. Others
    # identify a specific action, e.g. lending shoes or uploading a form.
    required = asked & (DETAILS.keys() | {'photo_id', 'electronic_signature'})
    if required:
        present = [concepts(c) for c in clauses]
        for detail in required:
            scope = specific or needed
            if detail == 'electronic_signature' and 'agreement' in scope:
                scope = {'agreement'}
            if detail in _PLATFORMS:
                scope = {'device'}
            if detail in _PLATFORMS or detail in {'reschedule', 'electronic_signature', 'lend', 'upload', 'fingerprint', 'badge', 'key', 'photo_id', 'weekend'}:
                if not any(detail in facts and (not scope or scope & facts) for facts in present):
                    return 'missing_qualifier'
            elif not any(detail in facts and (not scope or not (facts & SUBJECTS.keys())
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
    r'\b(?:approv(?:e|es|al|er|ing)|signs? off|authori[sz](?:e|es|ation)|(?:ال)?(?:اعتماد|موافقه)|يوافق|يعتمد)\b')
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
    r'\b(?:check(?:s|ed)?|verif(?:y|ies|ied|ication)|يتحقق|تتحقق|(?:ال|لل|ل)?تحقق|يدقق|تدقق)\b')
_ROLE_ACTIONS = (
    (re.compile(r'\b(?:chooses?|selects?|picks?|[يت]ختار|[يت]نتقي)\b'),
     re.compile(r'\b(?:\w+ (?:chooses|selects|picks)|(?:can|may|must|will) (?:choose|select|pick)|'
                r'(?:selected|chosen|picked) by|[يت]ختار|[يت]نتقي)\b')),
    (re.compile(r'\b(?:reviews?|[يت]راجع)\b'),
     re.compile(r'\b(?:\w+ reviews|(?:can|may|must|will) review|reviewed by|'
                r'(?:require[sd]?|needs?) \w+ review|[يت]راجع)\b')),
)
# A direct assignment needs an actor. "Delete the files" is an instruction,
# and "Who do I notify?" asks for a recipient, not the person sending notice.
_ASSIGNMENTS = tuple(
    (re.compile(rf'\b(?:who (?:(?:can|may|must|will|should) )?(?:{active})|(?:من|مين) (?:{ar})\w*)\b'),
     re.compile(rf'\b(?:(?!(?:not|never|can|may|must|will|should|to|for)\b)\w+ '
                rf'(?:(?:can|may|must|will|should) )?(?:{active})|'
                rf'(?:{passive}) by \w+|(?:{ar})\w* \w+)\b'))
    for active, passive, ar in (
        ('prints?', 'printed', '[يت]طبع'),
        ('deletes?|removes?', 'deleted|removed', '[يت]حذف|[يت]زيل'),
        ('informs?|notif(?:y|ies)', 'informed|notified', '[يت]بلغ|[يت]خطر'),
        ('escalates?', 'escalated', '[يت]صعد'),
        ('compensates?|reimburses?', 'compensated|reimbursed', '[يت]عوض'),
        ('signs?(?! off)', 'signed', '[يت]وقع'),
    )
)
_COLLECT = re.compile(r'\b(?:collects?|pick(?:s)? up|[اينت]ستلم(?:ون)?)\b')
_COLLECTION = re.compile(r'\b(?:collect(?:s|ed|ion)?|pick(?:ed|s)?[ -]?up|(?:ال)?استلام|[اينت]ستلم(?:ون)?)\b')
_COLLECT_TASK = re.compile(r'\b(?:who|which (?:team|person|department)) (?:(?:should|will|must|can) )?(?:collects?|picks? up)\b')
_COLLECTOR = re.compile(
    r'\b(?:\w+ (?:collects|picks up)|\w+ (?:must|will|should|can) (?:collect|pick up)|'
    r'(?:collected|picked up) by \w+|^(?!(?:after|before|during|when|please|to|do|never|not)\b)'
    r'(?:(?:the|our|your) )?(?:\w+ )?\w+ (?:collect|pick up))\b')
_DUTY = re.compile(r'\bwhose (?:job|duty|responsibility|task) is it to (\w+) ')
_DIRECT_DUTY = re.compile(r'\bwho (?:(?:should|must|will|can|may) )?(seal|change|replace|wrap|stamp|pack|label)s? ')
_REPLACE_TASK = re.compile(r'\b(?:مين|من) [يت](?:بدل|ستبدل|غير) ')
_RENEW_REQUEST = re.compile(r'\b(?:(?:can|may|do|should) (?:i|we) renew|[ان]جدد)\b')
_RENEWAL = re.compile(r'\b(?:renew(?:al|s|ed|ing)?|(?:ال|ل)?تجديد\w*|[اينت]جدد\w*)\b')
_RENEW_LOAN = re.compile(
    rf'{_RENEWAL.pattern} (?:(?:the|a|my|your|of|مده) ){{0,2}}(?:loans?|(?:ال)?(?:استعاره|اعاره))\b|'
    rf'\b(?:loans?|(?:ال)?(?:استعاره|اعاره)) (?:can be |may be |قابله ){_RENEWAL.pattern}')
_INDEPENDENT = re.compile(r'\b(?:independent(?:ly)?|مستقل[ها]?)\b')
CONTACT_ADDRESS = re.compile(
    r'\b(?:e-?mail address|(?:what|which) (?:is )?(?:the )?(?:approved )?e-?mail|(?:ال)?ايميل|'
    r'(?:عنوان|ل?اي|(?:ما|وش|ايش)(?: هو)?) (?:ال)?بريد)\b')
_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_LOCATION = re.compile(r'\b(?:where|اين|وين|location|region|موقع|مكان)\b')
_DESTINATION = re.compile(
    r'\b(?:(?:at|to|in|on) (?!(?:least|\d|(?:the |their |your )?(?:first|last|next) (?:day|week|month)))|'
    r'via|through|using|portal|office|server|'
    r'في (?!(?:ال)?(?:يوم|اسبوع|شهر|غضون|اول|اخر|\d))|عبر|الي|علي(?! الاقل)|(?:ال|ب|بال)?(?:مكتب|منصه|بوابه|خادم|استقبال|مقر|فرع))\b|@|https?://')
_LOCATION_ACTIONS = (
    re.compile(r'\b(?:take|bring|send|return|forward|drop off|go|ارسل|اودي|ارجع)\b'),
    re.compile(r'\b(?:stor(?:e|ed|age)|host(?:ed)?|(?:ال)?(?:تخزين|مخزنه)|تخزن|نخزن)\b'),
    re.compile(r'\b(?:upload(?:ed)?|submit(?:ted|ting)?|(?:ال)?(?:رفع|تقديم)|[انتيو]?(?:رفع|قدم))\b'),
    re.compile(r'\b(?:pick(?:ed)? up|collect(?:ion|ed)?|receive[sd]?|[اينت]ستلم|(?:ال)?استلام)\b'),
)
# In and on can introduce a deadline, condition or manner. Require a
# recognizable destination for those prepositions, even after an article.
_DROP_OFF = re.compile(
    r'\b(?:return|leave|drop off) ((?:(?!(?:and|then|to|in|at|on|by)\b)\w+ ){1,7})(?:'
    r'(?:to|at|inside|beside|near|into) (?:(?:the|a|an|our|your|their|this|that) '
    r'(?!(?:first|last|next|same|morning|afternoon|evening)\b)\w+|reception|storage|security|home)|'
    r'(?:in|on) (?:\w+ ){0,4}(?:desk|tray|shelf|counter|box|bin|slot|table|rack|cabinet|'
    r'drawer|locker|office|room|hall|building|floor|station|reception|storage))\b')
# Timing is meaningful only for the event that owns it. For instance a
# review mentioned after a reporting instruction may have its own deadline.
_EVENTS = (
    r'review(?:s|ed|ing)?|(?:ال)?مراجعه',
    r'pay(?:s|ment|ments)?|paid|(?:ال)?(?:دفع|سداد|تسديد)\w*|ل?تسديد\w*',
    r'(?:re)?deliver(?:y|ies|ed|ing)?|(?:ال)?تسليم',
    r'renew(?:s|al|ed|ing)?|(?:ال|ل)?تجديد\w*',
    r'replac(?:es?|ed|ing|ements?)|(?:ال)?استبدال|[ايتن]ستبدل',
    r'restor(?:e|ation)|recover(?:y)?|(?:ال)?استعاده',
    r'acknowledg\w+|اكد|تحديث\w*',
    r'expir(?:e|es|y|ation)|تنتهي|انتهاء|صلاحيه',
    r'correct(?:s|ion|ed|ing)?|(?:ال)?تصحيح|[يت]صحح',
    r'book(?:ing|ings)?|reserv(?:e|ed|ations?)|(?:ال)?حجز|[اينت]حجز',
    r'open(?:s|ed|ing)?|[يت]فتح|(?:ال)?فتح',
    r'late|lateness|grace|no[ -]show|not arrived|تاخر\w*|لم يحضر',
)
# Later stages need their own time and subject. An unrelated deadline
# elsewhere in the paragraph cannot date the complaint or reimbursement.
_FOLLOW_UP = (
    re.compile(r'\b(?:inspect(?:s|ion|ed|ing)?|(?:ال)?فحص|[تين]فحص)\b'),
    re.compile(r'\b(?:repl(?:y|ies)|respond\w*|response|acknowledg\w+|اكد|(?:ال)?رد|يرد|ترد|يردون|يجيب)\b'),
    re.compile(r'\b(?:appeal\w*|contest\w*|(?:ال)?اعتراض|يعترض|اعترض|يتظلم|تظلم)\b'),
    re.compile(r'\b(?:resol(?:ution|ve[sd]?|ving)|clos(?:ure|e[sd]?|ing)|(?:ال|ل|لل)?(?:حل|اغلاق))\b'),
    re.compile(r'\b(?:settle(?:ment|s|d)?|deposit(?:s|ed)?|(?:reach(?:es)?|hit|credit(?:ed)? to)\b'
               r"[^.;]{0,35}\b(?:bank|account)|(?:يصل|يودع|يدخل) (?:المبلغ|التعويض)|(?:ال)?ايداع)\b"),
)
_TIMED_EVENTS = tuple(re.compile(rf'\b(?:{event})\b') for event in _EVENTS)
_DURATION_QUERY = re.compile(
    r'\b(?:how (?:long|soon|quickly|early|far)|duration|period|deadline|longest|notice|interval|length of|'
    r'(?:ال)?(?:مده|مهله)|يستغرق|تستغرق|(?:و|ب)?كم (?:من )?(?:ال)?وقت)\b')
_ADVANCE = re.compile(
    r'\b(?:in advance|ahead|early|lead time|how (?:long|many \w+) before|مسبقا|كم (?:يوم|ساعه|دقيقه) قبل|'
    r'(?:و)?قبل\b.{0,60}\b(?:اطلب|اقدم|ارفع|طلب|تقديم|ابلغ|نقدم)|'
    r'(?:اطلب|اقدم|ارفع|طلب|تقديم|ابلغ|نقدم)\b.{0,60}\bقبل)\b')
_BEFORE = re.compile(r'\b(?:before|prior|notice|in advance|ahead|قبل|مسبقا)\b')


def requested_duration(query: str) -> bool:
    """Separate asking for time from mentioning time as background."""
    return bool(_DURATION_QUERY.search(query) or re.search(
        r'\b(?:time (?:limit|frame)|response time|how much (?:\w+ )?time|what time|[وب]?كم (?:عندي|عندنا|لدي|معي|معنا) وقت|متي (?:\w+ )?(?:ال)?وقت|'
        r'(?:ال)?وقت (?:ال)?(?:مسموح|متاح|لازم)|(?:و|ب)?كم (?:عدد )?(?:ال)?(?:ساعه|يوما?|دقيقه))\b', query))


def _applicable_limit(query: str, clause: str) -> bool:
    """Check that the stated requirement applies to the requested purchase amount."""
    def comparison(text: str) -> str | None:
        if re.search(r'\b(?:below|under|less than|fewer than|(?:ال)?اقل من|دون)\b', text):
            return 'below'
        if re.search(r'\b(?:above|over|or more|at least|and up|(?:او )?اكثر|فما فوق)\b', text):
            return 'above'
        return None

    tier = comparison(clause)
    if not tier:
        return True
    limits = approval_amounts(clause)
    amounts = approval_amounts(query)
    if limits is None or amounts is None or len(limits) > 1 or len(amounts) > 1:
        return False
    if not limits or not amounts:
        return True
    limit, amount = limits[0], amounts[0]
    side = comparison(query)
    if side:
        return side == tier and (amount <= limit if tier == 'below' else amount >= limit)
    return amount < limit if tier == 'below' else amount >= limit


_QUOTE_COUNT = re.compile(
    r'\b(?:how many (?:\w+ ){0,2}(?:quotes?|quotations?)|[وب]?كم (?:عدد )?(?:عرض|عروض))\b')
_COUNTED_QUOTES = re.compile(
    r'\b(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten) (?:written )?(?:quotes?|quotations?)|'
    r'و?عرض(?:ي|ين|ان)|و?عرض (?:سعر )?(?:مكتوبا? )?واحدا?|'
    r'و?(?:\d+|ثلاثه|اربعه|خمسه|سته|سبعه|ثمانيه|تسعه|عشره) عروض)\b')
_WRITTEN = re.compile(r'\b(?:written|in writing|مكتوب(?:ه|ا|ين|ان)?)\b')
_LOST = re.compile(
    r'\b(?:missing|lost|misplaced|lose|without (?:\w+ )?receipts?|ضاعت?|ضيعت|فقدت|فقدان|'
    r'(?:ال)?مفقوده?|بدون (?:ال)?ايصال(?:ات)?)\b')
_DISTANCE_RATES = tuple(
    re.compile(rf'(?:\b(?:per|each|لكل|عن كل)\s+|/\s*)(?:{unit})\b')
    for unit in (r'kilomet(?:re|er)s?|kms?|كيلو ?متر(?:ات)?|كم', r'miles?|ميل|اميال'))
_MILEAGE = re.compile(r'\b(?:mileage|(?:بدل|تعويض) (?:ال)?(?:مسافه|كيلو ?متر))\b')
_PERSONAL_VEHICLE = re.compile(
    r'\b(?:(?:my|your|own|personal|private|(?:employee|privately)[ -]owned) (?:cars?|vehicles?)|'
    r'(?:[بل]?ال|لل|[بل])?(?:سيار|مركب)(?:تي|تك|ته|تها|تهم|ه (?:ال)?(?:خاصه|شخصيه|موظف)))\b')
_EMPLOYEE_MILEAGE = re.compile(
    r"\b(?:(?:employees?|staff)(?:['’]s?)? mileage|mileage(?: (?:rate|allowance|reimbursement))? for (?:employees?|staff)|"
    r'(?:بدل|تعويض) المسافه للموظف(?:ين)?)\b')
_PRICE = re.compile(rf'{RIYAL.pattern}\s*\d+|\b\d+(?:[.٫]\d+)?\s*{RIYAL.pattern}')


def _expense_gap(query: str, clauses: list[str], scope: set[str]) -> str | None:
    """Keep conditions, quote counts and rates with the expense they qualify."""
    if 'receipt' in scope and _LOST.search(query) and _APPROVAL.search(query):
        if not any('receipt' in subjects(c) and _LOST.search(c) and _APPROVAL.search(c) for c in clauses):
            return 'missing_approver'
    if (quotes := _QUOTE_COUNT.search(query)) and not asks_width(query, quotes.start()):
        if not any(_COUNTED_QUOTES.search(c) and (not _WRITTEN.search(query) or _WRITTEN.search(c))
                   and _applicable_limit(query, c) for c in clauses):
            return 'missing_quantity'
    # A nightly cap or a fare per mile cannot establish a kilometre rate.
    units = [unit for unit in _DISTANCE_RATES if unit.search(query)]
    if units or _MILEAGE.search(query):
        prices = [c for c in clauses if _PRICE.search(c)]
        if _PERSONAL_VEHICLE.search(query):
            prices = [c for c in prices if _PERSONAL_VEHICLE.search(c) or _EMPLOYEE_MILEAGE.search(c)]
        if units:
            if not all(any(unit.search(c) for c in prices) for unit in units):
                return 'missing_amount'
        elif not any(unit.search(c) for c in prices for unit in _DISTANCE_RATES):
            return 'missing_amount'
    return None


_READINESS = re.compile(
    r'\b(?:ready|readiness|preparing|preparation|provisioning|set up|setup|'
    r'(?:ال)?تجهيز|جاهز[اه]?|جاهزيه|[يت]جهز)\b')
_AVAILABLE = re.compile(r'\b(?:available|activated?|activation|enabled|متاح[اه]?|تفعيل|يفعل)\b')
_TIME_REFERENCE = re.compile(
    r'\b(?:within|immediately|noon|midnight|[ap]\.m|ظهرا?|صباحا?|مساء|فجرا?|فورا|خلال|بحلول|'
    r'\d+(?:th|st|nd|rd))\b')


def readiness_notice(query: str, passage: str, arabic: bool) -> str | None:
    """Keep a source match separate from evidence of a completion time."""
    focus = question_focus(query)
    if not (requested_duration(focus) or re.search(r'\b(?:when|متي|موعد)\b', focus)):
        return None
    scope = subjects(focus)
    account = 'account' in scope

    def readiness(text: str) -> bool:
        return bool(_PREPARE.search(text) or _READINESS.search(text)
                    or (account and _AVAILABLE.search(text)))

    if not readiness(focus):
        return None
    # A date on the request or the handover cannot establish when the
    # requested item is ready. Check only the displayed language.
    for clause in re.split(r'\.(?=\s|$)|[;؛\n]', normalize(passage)):
        if not readiness(clause) or (scope and not scope <= subjects(clause)):
            continue
        if _CLOCK.search(clause) or _TIME_REFERENCE.search(clause) or _WEEKDAY.search(clause):
            return None
    if account:
        return ('لم أجد في المقطع الأول موعدًا واضحًا لجاهزية الحساب. قد تخص المواعيد المذكورة خطوات أخرى.'
                if arabic else 'The first passage gives no clear time for the account to be ready. '
                'Dates in the passage may refer to other steps.')
    return ('لم أجد في المقطع الأول موعدًا واضحًا لاكتمال التجهيز. قد تخص المواعيد المذكورة خطوات أخرى.'
            if arabic else 'The first passage gives no clear completion time. '
            'Dates in the passage may refer to other steps.')


def _time_gap(query: str, clauses: list[str], scope: set[str]) -> str | None:
    """Keep processing times apart from validity and advance notice."""
    query = question_focus(query)
    elapsed = requested_duration(query) or bool(not count_target(query) and _CLOCK.search(query) and re.search(
        r'\b(?:how many|[وب]?كم|عدد)\b', query))
    asks_when = re.search(r'\b(?:when (?:do|does|will|is|must|should|can|are)|متي)\b', query) and not _ROLE_QUESTION.search(query)
    if not elapsed and not asks_when:
        return None
    timed = [c for c in clauses if _CLOCK.search(c) or _TIME_REFERENCE.search(c) or re.search(r'\bمباشره\b', c)]
    if not timed:
        return 'missing_duration'
    if asks_when and _COLLECT.search(query) and not any(_COLLECTION.search(c) for c in timed):
        return 'missing_action'
    if re.search(r'\b(?:interval|between|بين|فاصل)\b', query) and not any(
            re.search(r'\b(?:between|apart|interval|gap|بين|فاصل)\b', c) for c in timed):
        return 'missing_duration'
    # A check-in deadline or an arrival time cannot establish the length
    # of the event. Use only elapsed-time clauses for the remaining checks.
    if (re.search(r'\b(?:how long|how many \w+)\b.*\b(?:takes?|lasts?)\b|\b[يت]ستغرق\b', query)
            and not _BEFORE.search(query)):
        timed = [c for c in timed if not _BEFORE.search(c) and re.search(
            r'\b(?:takes?|lasts?|duration|long|for|valid|expire\w*|within|'
            r'[يت]ستغرق|[يت]ستمر|[يت]نتهي|(?:ال)?مده|لمده|خلال)\b', c)]
        if not timed:
            return 'missing_duration'
    objects = scope - {'incident'} or scope
    for stage in _FOLLOW_UP:
        if stage.search(query) and not any(stage.search(c) and (not objects or objects & subjects(c)) for c in timed):
            return 'missing_action'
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


_REPORT_CANCEL = re.compile(
    r'\b(?:cancel(?:s|led|ling)?|withdraw(?:s|ing)?|clos(?:e|ing)|[ايتن]قفل|ل?اقفال|ل?اغلاق|[ايتن]غلق|ل?الغاء|[يتا]لغي|سحب)\s+'
    r'(?:(?:a|the|my|your|our|طلب|تقديم|طلب الغاء) )?(?:(?:loss|incident|theft|lost device) )?'
    r'(?:report|(?:ال)?بلاغ\w*)\b')
_FREQUENCY = re.compile(r'\b(?:how often|how frequently|frequency|كل كم|كم مره|دوريه)\b')
_CADENCE = re.compile(
    r'\b(?:daily|weekly|monthly|quarterly|annually|yearly|يوميا|اسبوعيا|شهريا|سنويا|'
    r'(?:every|each|per|once|twice|كل|مره|مرتين) (?:\w+[ -]){0,2}' + _CLOCK.pattern + r')\b')
_RECURRING_ACTIONS = (
    re.compile(r'\b(?:audit\w*|(?:ال)?تدقيق|[نتي]دقق)\b'),
    re.compile(r'\b(?:re-?submi\w*|submit\w* again|اعاده تقديم)\b'),
    re.compile(r'\b(?:review\w*|(?:ال)?مراجعه|[نتي]راجع)\b'),
)
_LOG_TASK = re.compile(r'\b(?:i|we|you|they|must|should) (?:log|record)\b')
_LOG_ACTION = re.compile(r'\b(?:log(?:s|ged|ging)?|record(?:s|ed|ing)?)\b')
_DOCUMENT = re.compile(r'\b(?:documents?|papers?|forms? of id|(?:ال)?(?:مستندات|وثائق|اوراق))\b')
_PROOF = re.compile(r'\b(?:id(?:entification)? card|photo id|passport|licen[cs]e|badge|'
                    r'(?:ال)?بطاقه|جواز|رخصه)\b')
_AGE = re.compile(r'\b(?:how (?:old|recent|new)|maximum age|age limit|كم عمر|ما عمر|(?:ال)?حد الاقصي لعمر)\b')
_WEEKDAY = re.compile(r'\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)days?|'
                      r'(?:ال)?(?:سبت|احد|اثنين|ثلاثاء|اربعاء|خميس|جمعه))\b')
_CONTACT_TASK = re.compile(r'\b(?:who (?:contacts?|(?:is )?responsible for contacting)|'
                           r'(?:مين|من) (?:يتواصل|يتصل|يكلم|(?:يتولي|(?:المسؤول|المكلف) عن) (?:ال)?(?:تواصل|اتصال)))\b')
_CONTACT_ACTOR = re.compile(r'\b(?:\w+ (?:contacts|(?:must|should|will) contact) \w+|(?:يتواصل|يتصل|يكلم|يتولي) \w+|'
                            r'\w+ (?:مسؤول|مكلف) عن (?:ال)?(?:تواصل|اتصال))\b')


_STORE = re.compile(r'\b(?:(?:document|file) (?:store|repository)|(?:ال)?مستودع (?:ال)?(?:وثائق|ملفات))\b')
_PERSONAL = re.compile(r'\b(?:personal|own|privately owned|(?:ال)?شخصيه?)\b')
_FORMAT = re.compile(r'\b(?:formats?|file types?|extensions?|(?:ال)?(?:صيغه|صيغ|امتدادات|تنسيقات))\b')
_FORMAT_VALUE = re.compile(r'\b(?:pdf|jpe?g|png|gif|tiff?|docx?|xlsx?|csv|any format|اي صيغه)\b')
_CHANNEL = re.compile(r'\b(?:channels?|(?:ال)?(?:قناه|قنوات))\b')
_CHANNEL_VALUE = re.compile(
    r'\b(?:portal|phone|call|e-?mail|website|app|branch|in person|'
    r'(?:ال|ب|بال)?(?:بوابه|منصه|تطبيق|هاتف|اتصال|بريد|موقع|فرع|مكالمه)|شخصيا)\b|@|https?://')
_PAYMENT = re.compile(r'\b(?:payments?|bank|banking|(?:ال|ل|لل)?(?:دفع|سداد|دفعه|تحويل|بنكيه))\b')
_CORRECT = re.compile(r'\b(?:correct(?:s|ion|ing)?|fix(?:es|ing)?|(?:ال)?تصحيح|[ايتن]صحح)\b')
_CORRECTOR = re.compile(
    r'\b(?:\w+ (?:corrects|fixes|(?:must|should|will) (?:correct|fix))|'
    r'(?:responsible for|handles) (?:correct|fix)\w*|(?:corrected|fixed) by|'
    r'[يت]صحح \w+|(?:مسؤول\w*|مكلف\w*) (?:عن|ب) ?(?:ال)?تصحيح|'
    r'(?:يتولي|تتولي|علي) \w+(?: \w+)? (?:ال)?تصحيح|تصحيح \w+ (?:من )?مسؤوليه)\b')


def _object_words(phrase: str) -> list[str]:
    """Keep the direct object up to a qualifier or auxiliary."""
    words = WORDS.findall(re.split(
        r'\b(?:for|of|after|before|during|when|from|at|in|on|to|do|does|is|are|can|should|must|will)\b',
        phrase, maxsplit=1)[0])
    return [w for w in words if w not in {'the', 'a', 'an', 'my', 'our', 'your', 'it', 'them', 'this', 'these'}]


def object_head(phrase: str) -> str | None:
    words = _object_words(phrase)
    return words[-1] if words else None


def item_pattern(phrase: str) -> str:
    """Keep noun modifiers. A location may be implicit, but a conflicting location is a mismatch."""
    phrase = re.sub(r'^(?:(?:should|must|can|is|are|be|of|the|a|an|my|our|your) )+', '', phrase.strip())
    phrase = re.split(r'\b(?:do|does|should|must|can|be|is|are|during|when|for|if|before|after)\b|[?.!,]',
                      phrase, maxsplit=1)[0].strip()
    item, *place = re.split(r'\b(on|in|of|at)\b', phrase, maxsplit=1)
    target = re.escape(item.strip())
    if place and target:
        location = re.sub(r'^(?:a|an|the) ', '', place[1].strip())
        target += rf'(?: {place[0]} (?:(?:a|an|the) )?{re.escape(location)}|(?! (?:on|in|of|at)\b))'
    return target


_NEGATIVE = re.compile(
    r"\b(?:(?:no|not)(?! (?:more|less) than\b)|never|avoid|without|cannot|\w+n['’]t|"
    r"لا|لم|لن|ليس|ليست|بدون|تجنب|يمنع)\b")


def affirmative_parts(clauses: list[str]) -> list[str]:
    """Keep an assignment before a restriction, e.g. 'Clerks pack the files without tape'."""
    return [_NEGATIVE.split(part, maxsplit=1)[0].strip() for clause in clauses
            for part in re.split(r'[,،]|\b(?:but|instead|بل|لكن)\b', clause)]


def _drop_destination(item: list[str], clause: str) -> bool:
    for action in _DROP_OFF.finditer(clause):
        stated = _object_words(action[1])
        if not item or stated == item[-1:] or (stated and stated[-1] == item[-1] and set(item) <= set(stated)):
            return True
    return False


def _recorded_item(phrase: str, clause: str) -> bool:
    requested = _object_words(phrase)
    for action in _LOG_ACTION.finditer(clause):
        recorded = clause[action.end():action.end() + 180]
        if requested and requested[-1] == 'count':
            recorded = re.sub(r'\b(?:number|count) of (\w+)\b', r'\1 count', recorded)
        words = {w.removesuffix('s') for w in _object_words(recorded)}
        if requested and all(w.removesuffix('s') in words for w in requested):
            return True
    return False


def _duty_assigned(verb: str, phrase: str, clauses: list[str]) -> bool:
    """Match a transitive action with an explicit actor and the requested object."""
    item = item_pattern(phrase)
    if not item:
        return False
    item = rf'(?:(?:the|a|an|our|your) )?{item}'
    stem = verb.removesuffix('e')
    if re.fullmatch(r'[^aeiou]+[aeiou][bdgmnprt]', verb):
        stem += verb[-1]
    past = stem + 'ed'
    gerund = stem + 'ing'
    actor = r'(?!(?:can|may|must|will|should|to|for|and|then|please|do|always|sometimes)\b)\w+'
    plural = r'(?!(?:always|sometimes|afterwards|otherwise|this|is|has|does)\b)(?:\w+s|staff|personnel)'
    # "By" also introduces deadlines and methods, e.g. "by hand".
    passive_actor = (
        rf'(?!(?:(?:the|a|an|early|late) ){{0,2}}(?:\d|{_WEEKDAY.pattern}|(?:hand|machine|mail|post|'
        rf'noon|midnight|morning|evening|tomorrow|tonight|end|start|close|closing|next|each|every)\b)){actor}')
    assigned = re.compile(
        rf'\b(?:{actor} (?:{verb}(?:s|es)|(?:must|should|will|can|may) {verb}|'
        rf'(?:is|are) responsible for {gerund}) {item}|'
        rf'{plural} {verb} {item}|'
        rf'{item} (?:(?:is|are|must be|should be) )?{past} by {passive_actor})\b')
    return any(assigned.search(c) for c in affirmative_parts(clauses))


def _replacement_assigned(phrase: str, clauses: list[str]) -> bool:
    """Arabic allows the actor before or after the verb. An imperative supplies no actor."""
    item = re.split(r'\b(?:في|علي|عند|اذا|بعد|قبل|كل|حين|لما)\b|[؟?.،]', phrase, maxsplit=1)[0].strip()
    if not item:
        return False
    verb = r'[يت](?:بدل|ستبدل|غير)'
    actor = r'(?!(?:ثم|عند|اذا|بعد|قبل|ان|عندما|كل|يجب)\b)\w+'
    assigned = re.compile(rf'\b(?:{verb} {actor}(?: ال\w+){{0,2}}|{actor} {verb}) {re.escape(item)}\b')
    return any(assigned.search(c) for c in affirmative_parts(clauses))


def _field_gap(query: str, clauses: list[str], scope: set[str]) -> str | None:
    """Require the requested object beyond general references to its topic."""
    focus = question_focus(query)
    if duty := _DUTY.search(focus) or _DIRECT_DUTY.search(focus):
        if not _duty_assigned(duty[1], focus[duty.end():], clauses):
            return 'missing_action'
    if replacement := _REPLACE_TASK.search(focus):
        if not _replacement_assigned(focus[replacement.end():], clauses):
            return 'missing_action'
    if _RENEW_REQUEST.search(focus):
        objects = subjects(focus) | (concepts(focus) & {'lend'})
        renewal = _RENEW_LOAN if 'lend' in objects else _RENEWAL
        if not any(renewal.search(c) and (not objects or objects & concepts(c)) for c in clauses):
            return 'missing_action'
    if task := _COLLECT_TASK.search(focus):
        item = object_head(focus[task.end():])
        if not any(_COLLECTOR.search(c) and (not item or item in WORDS.findall(c)) for c in clauses):
            return 'missing_action'
    # A device requirement says nothing about a particular repository.
    if _STORE.search(query) and not any(
            _STORE.search(c) and (not _PERSONAL.search(query) or _PERSONAL.search(c)) for c in clauses):
        return 'missing_field'
    # A requirement to use an approved format or channel does not name one.
    if _FORMAT.search(focus):
        objects = {'receipt'} if 'receipt' in scope else scope
        if not any(_FORMAT_VALUE.search(c) and (not objects or objects & subjects(c)) for c in clauses):
            return 'missing_field'
    if _CHANNEL.search(focus) and re.search(r'\b(?:which|what|ما|وش|اي|ايش)\b', focus):
        candidates = [c for c in clauses if _CHANNEL_VALUE.search(c)]
        if _PAYMENT.search(query):
            candidates = [c for c in candidates if _PAYMENT.search(c)]
        elif scope:
            candidates = [c for c in candidates if scope & subjects(c)]
        if not candidates or (_VERIFY.search(query) and not any(
                _VERIFY.search(c) or _CHANNEL.search(c) for c in candidates)):
            return 'missing_field'
    if _ROLE_QUESTION.search(focus) and _CORRECT.search(focus):
        objects = {'invoice'} if 'invoice' in scope else scope
        if not any(_CORRECTOR.search(c) and (not objects or objects & subjects(c)) for c in clauses):
            return 'missing_action'
    if _REPORT_CANCEL.search(focus) and not any(_REPORT_CANCEL.search(c) for c in clauses):
        return 'missing_action'
    if 'identity' in scope and _DOCUMENT.search(focus):
        if not any('identity' in subjects(c) and _PROOF.search(c) for c in clauses):
            return 'missing_field'
    if _FREQUENCY.search(focus):
        actions = [action for action in _RECURRING_ACTIONS if action.search(focus)]
        log_task = _LOG_TASK.search(focus)
        objects = scope - {'vendor'} or scope
        # A cadence on a second instruction cannot date the first one.
        segments = (part for c in clauses for part in re.split(r'\b(?:and|then|but)\b', c)) if log_task else clauses
        if not any(_CADENCE.search(c) and all(action.search(c) for action in actions)
                   and (not log_task or _recorded_item(focus[log_task.end():], c))
                   and (not objects or objects & subjects(c)) for c in segments):
            return 'missing_frequency'
    if _AGE.search(focus):
        objects = subjects(focus) or scope
        if not any(_CLOCK.search(c) and re.search(
                r'\b(?:old|issued|recent|dated|valid|age|عمر\w*|اصدار\w*|صلاحيه)\b', c)
                and (not objects or objects & subjects(c)) for c in clauses):
            return 'missing_age'
    if (day := _WEEKDAY.search(focus)) and re.search(r'\b(?:when|time|hours|متي|الساعه|ساعات|(?:ال)?(?:اوقات|مواعيد))\b', focus):
        if not any((day[0] in c or re.search(r'\b(?:daily|يوميا)\b', c))
                   and re.search(r'\d|الساعه|noon|midnight', c) and (not scope or subjects(c) & scope)
                   for c in clauses):
            return 'missing_schedule'
    if _CONTACT_TASK.search(focus):
        target = subjects(focus)
        if not any(_CONTACT_ACTOR.search(c) and target <= subjects(c) for c in clauses):
            return 'missing_action'
    return None


def clause_gap(query: str, clauses: list[str]) -> str | None:
    """Keep requested actors, destinations and time units with their actions."""
    scope = subjects(query)
    if gap := _field_gap(query, clauses, scope):
        return gap
    if address := CONTACT_ADDRESS.search(query):
        # An address for a different recipient in the same policy is insufficient.
        recipient = re.search(r'\b(?:ask|contact|reach|email) (?:the )?(\w+)(?: (\w+))?', query[address.end():])
        destination = set(recipient.groups()) if recipient else set()
        destination -= {None, 'my', 'to', 'for', 'about', 'address', 'should', 'do'}
        process = scope & {'registration', 'onboarding', 'invoice'}
        if not any(_EMAIL.search(c) and (not destination or destination.intersection(WORDS.findall(c)))
                   and (not process or process & subjects(c)) for c in clauses):
            return 'missing_field'
    if gap := _expense_gap(query, clauses, scope):
        return gap
    if _ROLE_QUESTION.search(query) and (issue := _ISSUE.search(query)):
        # Check the object of the verb. A common recipient or location cannot
        # establish which item was supplied.
        direct = re.split(r'\b(?:to|for|at|in|الي|في)\b', query[issue.end():], maxsplit=1)[0]
        objects = (concepts(direct) & SUBJECTS.keys()) or scope
        issuer = re.compile(r'\b(?:\w+ (?:issues|distributes|provides|supplies)|'
                            r'(?:issued|provided|distributed|supplied) by|(?:يصرف|يوفر|يوزع|يسلم) \w+)\b')
        if not any(issuer.search(c) and (not objects or concepts(c) & objects) for c in clauses):
            return 'missing_issuer'
    if _APPROVAL.search(query) and (_ROLE_QUESTION.search(query) or 'purchase' in scope):
        objects = {'compensation'} if 'compensation' in scope else scope
        if not any(_APPROVER.search(c) and (not objects or concepts(c) & objects)
                   and _applicable_limit(query, c) for c in clauses):
            return 'missing_approver'
    if _ROLE_QUESTION.search(query):
        for request, assignment in _ROLE_ACTIONS + _ASSIGNMENTS:
            if request.search(query) and not any(assignment.search(c) for c in clauses):
                return 'missing_action'
    if _ROLE_QUESTION.search(query) and _PREPARE.search(query) and not any(_PREPARE.search(c) for c in clauses):
        return 'missing_action'
    if _ROLE_QUESTION.search(query) and _VERIFY.search(query):
        if not any(_VERIFY.search(c) and (not _INDEPENDENT.search(query) or _INDEPENDENT.search(c))
                   for c in clauses):
            return 'missing_verifier'
    if _LOCATION.search(query):
        # A recipient can be a location for a report. Storage and submission
        # requests also need the actual operation and a destination.
        objects = scope - {'incident'} or scope
        drop = LEAVE_AT.search(query)
        for action in _LOCATION_ACTIONS:
            if drop and action is _LOCATION_ACTIONS[0]:
                continue
            if action.search(query) and not any(
                    action.search(c) and _DESTINATION.search(c) and (not objects or subjects(c) & objects)
                    for c in clauses):
                return 'missing_location'
    if re.search(r"\b(?:what(?: is|['’]s) (?:the )?(?:\w+ ){0,2}budget|annual budget|ميزانيه (?:ال)?سنويه|(?:ال)?سنوي(?:ه)? (?:ل|لل)?ميزانيه)\b", query):
        if not any(re.search(r'\b(?:budget|(?:ال|ل|لل)?ميزانيه)\b', c) and re.search(r'\d', c)
                   and (not scope or concepts(c) & scope) for c in clauses):
            return 'missing_amount'
    if re.search(r'\b(?:rate|amount|how much|كم|بدل)\b', query):
        cost = concepts(query) & {'meal', 'breakfast', 'hotel', 'transport', 'parking'}
        if cost and not any(cost & concepts(c) and re.search(r'\d|free|مجانا', c) for c in clauses):
            return 'missing_amount'
    return _time_gap(query, clauses, scope)
