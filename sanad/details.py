"""Lexical checks on hybrid candidates, after ranking. These cannot prove support."""
from __future__ import annotations

import re
from collections.abc import Collection

from .quantities import (
    DIMENSION_QUESTION,
    count_gap,
    count_pronoun,
    count_target,
    dimension_stated,
    requested_unit,
)
from .quantities import UNIT as _UNIT
from .requirements import (
    CONTACT_ADDRESS,
    affirmative_parts,
    clause_gap,
    domestic_booking,
    item_pattern,
    object_head,
    question_focus,
    requested_duration,
    subject_gap,
)
from .retrieval import tokenize
from .text import normalize
from .vocabulary import RIYAL, alternatives, concepts, numeric_form, period_forms, subjects

_DURATION = re.compile(
    r'\b(?:how long|how soon|how quickly|how early|duration|length of|time|notice|'
    r'(?:ال)?(?:مده|وقت)|يستغرق|تستغرق)\b')
_MONEY = re.compile(RIYAL.pattern + r'|[%$٪]')
_CHARGES = tuple(set(tokenize(words, True)) for words in (
    'tax taxes VAT ضريبة ضرائب', 'fee fees رسوم', 'fine fines غرامة غرامات', 'insurance تأمين'))
_PAYROLL = re.compile(
    r'\b(?:salar(?:y|ies)|wages?|payroll|'
    r'(?:[بل]?ال|لل|[بل])?(?:راتب|رواتب|اجر|اجور)(?:ي|ك|نا|كم|ه|ها|هم)?)\b')
_DEDUCTION = re.compile(r'\b(?:deduct(?:s|ed|ing|ions?)?|(?:[يتن]خصم(?:ون)?|(?:ال)?خصم(?:ا|ات|ومات)?))\b')
_COST = set(tokenize('price cost سعر تكلفة', True)) | set.union(*_CHARGES)
_FINANCIAL = _COST | set(tokenize(
    'payment budget compensation reimbursement pay refund allowance salary salaries '
    'تعويض بدل ميزانية سداد أجر راتب رواتب', True))
_LIMIT = re.compile(r'\b(?:minimum|maximum|cap|limit|(?:ال)?(?:قيمه|حد|سقف))\b')
_AMOUNT = re.compile(
    r'\b(?:what amount|(?:what (?:is|was|will be)|at what) (?:the )?(?:\w+ ){0,3}amount|'
    r'(?:كم|ما) (?:هو )?(?:ال)?مبلغ)\b')
_GENERIC_FIELDS = {
    'document', 'item', 'requirement', 'information', 'detail', 'step', 'team',
    'department', 'person', 'rule', 'process', 'action', 'condition', 'type', 'kind',
    'time', 'day', 'date', 'amount', 'number', 'limit', 'deadline', 'rate',
}
_ASKS_LIST = re.compile(r'\bwhat (?:must|should|do) (?:i|we) (?:provide|submit|include|bring)\b')
_REFERRAL = re.compile(r'\b(?:who|whom|which (?:team|department|person)|من|مين|اي (?:فريق|جهه|قسم))\b')
_CONTACT = re.compile(r'\b(?:contact|ask|reach|[ايت]?تواصل|اتصل|اسال)\b')
_SECOND_QUESTION = re.compile(
    r'[?؟]\s*(?=\w)|\band (?=(?:what|who|where|when|how|why|which)\b)|'
    r'\bو(?=(?:ماذا|كيف|اين|متي|لماذا|كم)\b)')
_DISCLAIMER = re.compile(r'\b(?:does not specify|not specified|no .+ specified|لا تحدد|لم تحدد)\b')
_NUMBER = re.compile(r'\d|\b(?:one|two|three|واحد|اثنين|ثلاثه|عرضي)\b')


# A temporary permit does not establish eligibility for temporary workers.
_AR_WORKER = r'(?:[كب]?ال|لل|[لكب])?(?:موظف|عامل|عمال)(?:ه|ات|ون|ين)?'
_WORKER_STATUS = tuple(
    re.compile(rf'\b(?:{en}\s+(?:employees?|workers?|staff)|{_AR_WORKER}\s+(?:ال)?{ar}(?:ه|ات|ون|ين)?)\b')
    for en, ar in (('temporary', 'مؤقت'), ('permanent', 'دائم'), ('seasonal', 'موسمي'),
                   ('part[ -]time', 'بدوام جزئي'), ('full[ -]time', 'بدوام كامل'))
)
_WORKER_TYPES = tuple(
    re.compile(rf'\b(?:{en}s?|(?:ال|لل|ل)?{ar}(?:ه|ات|ون|ين)?)\b')
    for en, ar in (('contractor', 'متعاقد'), ('intern', 'متدرب'), ('trainee', 'متدرب'))
)


def _base(word: str) -> str:
    """Compare a few plural, verb and Arabic possessive endings."""
    if RIYAL.fullmatch(word):
        return 'sar'
    for suffix in ('ing', 'ed', 's', 'ات', 'تها', 'ته', 'ه'):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word.removesuffix(suffix)
    return word


def inflected_overlap(terms: set[str], source: set[str]) -> set[str]:
    """Return extra stems, without counting a literal match twice."""
    literal = {_base(t) for t in terms & source}
    return ({_base(t) for t in terms} & {_base(t) for t in source}) - literal


def asks_for_contact(query: str) -> bool:
    """A request for a referral can be answered even when the benefit is unspecified."""
    return bool(_REFERRAL.search(query) and _CONTACT.search(query))


def _asks_for_officeholder(query: str) -> bool:
    """This handbook has no staff directory. Decline identity lookups, not referrals."""
    question = ' '.join(query.split()).rstrip(' ?؟.!')
    role = (r'(?:(?:the|my|our|your) )?(?:current )?(?:\w+ ){0,3}'
            r'(?:manager|director|lead|head|officer|supervisor|coordinator|owner)')
    if (re.search(r"\bwho(?: is|['’]s) " + role + r'(?=$|[^\w ]| (?:of|for|in|at|now|today)\b)', question)
            or re.search(r"(?:^|\bwhat(?: is|['’]s) (?:the )?)(?:full )?name of " + role + r'\b', question)
            or re.search(r"\bwhat(?: is|['’]s) " + role + r"['’]s (?:full )?name\b", question)):
        return True
    # Treat مسؤول as a role in a name request or a definite title like مسؤول العمليات.
    title = r'(?:ال)?(?:مدير|رئيس|مشرف|منسق)ه?'
    return bool(re.search(
        rf'(?:^|[?؟.،] *)(?:(?:(?:ما|وش|ايش)(?: هو)? )?اسم (?:{title}|(?:ال)?مسؤوله?)(?! (?:مطلوب|لازم)\b)|'
        rf'(?:من|مين)(?: هو| هي)? (?:{title}|(?:ال)?مسؤوله?(?=(?: ال\w+)*$)))\b', question))


_ATTRIBUTE = re.compile(
    r'\b(?:what|which) (?:is (?:the )?)?(?:\w+ ){0,2}?'
    r'(colou?r|size|weight|capacity|resolution|scale|width|height|depth|diameter|temperature)\b|'
    r'\b(?:وش|ايش|ما|اي|كم) (?:(?:هو|هي) )?(?:ال)?'
    r'(لون|مقاس|حجم|وزن|سعه|دقه|مقياس|عرض(?! سعر)|ارتفاع|عمق|قطر|حراره)\b')
_AR_CHOICE = re.compile(r'\b[لب]?اي (\w+)\b')
_NUMBERING_START = re.compile(
    r'\b(?:من اي رقم|باي رقم|ما اول رقم في) (?:[نيت]بدا )?(?:ال)?ترقيم (.+)')
_COLOUR = (
    r'(?:red|green|blue|yellow|orange|purple|pink|violet|brown|black|white|gr[ae]y|'
    r'gold|silver|beige|teal|turquoise|indigo|amber|navy|maroon|cyan|magenta|'
    r'mauve|lavender|lilac|crimson|scarlet|coral|ivory|olive|lime|tan)')
_AR_COLOUR = (
    r'(?:احمر|حمراء|اخضر|خضراء|ازرق|زرقاء|اصفر|صفراء|ابيض|بيضاء|اسود|سوداء|'
    r'(?:برتقالي|بنفسجي|وردي|بني|رمادي|ذهبي|فضي|فيروزي|كحلي|ارجواني)ه?)')
_LIGHT_ACTION = re.compile(r'\b(flash|blink|glow|shine|turn)\b')
_GENERAL_CHOICES = set('قسم فريق جهه شخص يوم ساعه وقت وحده نوع مكتب طريقه مرحله تاريخ'.split())
_DIMENSION_PAIR = re.compile(
    r'\b\d+(?:\.\d+)?\s*(?:by|x|×)\s*\d+(?:\.\d+)?\s*'
    r'(?:mm|cm|m|inches|feet|pixels?|(?:milli|centi)?met(?:er|re)s?)\b')


def _required_dimensions(item: str, facts: list[str]) -> bool:
    """An example or a second product can have dimensions of its own."""
    noun = re.escape(item)
    instruction = re.compile(
        rf'\b(?:(?:submit|provide|bring|supply|use|prepare|send|include|require[sd]?) (?:\w+ ){{0,3}}'
        rf'{noun} (?:measuring |of )?|{noun} (?:must measure|should measure|measures) ){_DIMENSION_PAIR.pattern}')
    return any(instruction.search(c) for c in facts)


def _named_colour(phrase: str, arabic: bool, facts: list[str]) -> bool:
    """A named colour can qualify an object directly or describe its light output."""
    if arabic:
        item = re.split(r'\b(?:في|عند|قبل|بعد|اذا)\b|[؟?.،]', phrase, maxsplit=1)[0].strip()
        if not item:
            return False
        named = rf'{re.escape(item)} (?:هو |هي |باللون )?(?:ال)?{_AR_COLOUR}'
    else:
        action = _LIGHT_ACTION.search(phrase)
        item = item_pattern(phrase[:action.start()] if action else phrase)
        if not item:
            return False
        if action:
            named = rf'{item} (?:(?:must|should|will) )?{action[1]}(?:es|s)? {_COLOUR}'
        else:
            named = rf'{_COLOUR} {item}|{item} (?:is|are|must be|should be) {_COLOUR}'
    pattern = re.compile(rf'\b(?:{named})\b')
    return any(pattern.search(c) for c in affirmative_parts(facts))


def _numbering_start(phrase: str, facts: list[str]) -> bool:
    """A sequence can start at a single digit. Keep its object with the starting value."""
    item = re.split(r'\b(?:في|عند|قبل|بعد|اذا)\b|[؟?.،]', phrase, maxsplit=1)[0].strip()
    if not item:
        return False
    start = re.compile(
        rf'\b(?:[يتن]?رقم|(?:ال)?ترقيم) {re.escape(item)} (?:ابتداء )?(?:من (?:الرقم )?|بالرقم )\d+\b'
        rf'(?! (?:{_UNIT.pattern}|{_MONEY.pattern}))')
    return any(start.search(c) for c in affirmative_parts(facts))


def _missing_field(query: str, source: set[str], facts: list[str]) -> bool:
    body = ' '.join(facts)
    # A specific object requested by name needs more than surrounding topic words.
    # Broad requests for lists or instructions can be answered without repeating
    # the generic noun (e.g. "which documents" can be a list of documents).
    if axis := DIMENSION_QUESTION.search(query):
        if not dimension_stated(axis[1], item_pattern(query[axis.end():]), affirmative_parts(facts)):
            return True
    if attribute := _ATTRIBUTE.search(query):
        field = attribute[1] or attribute[2]
        if field in {'color', 'colour', 'لون'}:
            if not _named_colour(query[attribute.end():], field == 'لون', facts):
                return True
        elif not requested_unit(query) and not re.search(rf'\b(?:ال)?{field}\b', body):
            item = object_head(query[attribute.end():])
            if field != 'size' or not item or not _required_dimensions(item, facts):
                return True
    numbering = _NUMBERING_START.search(query)
    if numbering:
        if not _numbering_start(numbering[1], facts):
            return True
    elif (choice := _AR_CHOICE.search(query)) and not CONTACT_ADDRESS.search(query):
        noun = choice[1]
        if (noun != 'لون' and noun not in _GENERAL_CHOICES and noun not in source
                and not re.search(rf'\b(?:[بل]ال|لل|ال|[لب])?{noun}\b', body)):
            return True
    focus = re.search(
        r'\bwhich (?!of\b)'
        r'(\w+)(?: (\w+) (?=(?:can|do|does|should|must|is|are|will)\b))?', query)
    # Formats, channels and email addresses need concrete values, checked in clause_gap.
    if (focus and not CONTACT_ADDRESS.match(query, focus.start())
            and not re.match(r'which (?:(?:file|approved) )?(?:formats?|channels?|file types?|colou?r)\b', query[focus.start():])):
        for word in focus.groups():
            if not word or word in _GENERIC_FIELDS or word.removesuffix('s') in _GENERIC_FIELDS:
                continue
            if word not in source and not inflected_overlap({word}, source):
                return True
    if re.search(r'\b(?:email address|عنوان البريد)\b', query):
        return '@' not in body
    call_number = re.search(r'\bnumber\b', query)
    call_number = call_number and re.search(r'\b(?:call|dial|phone|telephone|extension)\b', query)
    if call_number or (not numbering and re.search(r'\b(?:رقم|number of the|which number|account number)\b', query)):
        # A long number alone could be a price, an employee count or a date.
        # Require an identifier label and exclude amounts and time quantities.
        stripped = re.sub(_MONEY.pattern + r'\s*\d+|\d+\s*(?:' + _MONEY.pattern + '|' + _UNIT.pattern + ')', '', body)
        stripped = re.sub(r'\bمن \d+ الي \d+\b', '', stripped)
        return not re.search(r'\b(?:رقم|هاتف|اتصل|phone|call|extension|number)\b[^.;؛\d]{0,50}\d{3,}', stripped)
    named = re.search(r'\b(?:اسم|name of the|location of the|where is the) (\w+)', query)
    return bool(named and set(tokenize(named[1], True)) - source)


def _notice_only(query: str, body: str) -> bool:
    """Days before an event describe advance notice, not the event's length."""
    without_notice, notices = re.subn(r'\bdays before\b|\bقبل\b[^.؛]{0,50}\bايام\b', '', body)
    # A separate quantified duration may explicitly supply an allowance.
    # A calendar label such as "the first day" is not another allowance.
    if not notices or re.search(r'\b(?:\d+|one|two|three) (?:business )?' + _UNIT.pattern, without_notice):
        return False
    if re.search(r'\b(?:before|prior|advance|ahead|notice|lead time|how early|و?قبل|اقدم|ل?تقديم)\b', query):
        # Keep modifiers such as a particular leave type attached to the noun.
        leave_type = re.search(
            r'\b(?:for|of) (?:(?:a|an|the|my|our|your|their|his|her) )?(?:(\w+) )?leave\b', query)
        return bool(leave_type and leave_type[1] and leave_type[1] + ' leave' not in body)
    # A question about the submission time still asks for a deadline.
    return not re.search(r'\b(?:when|what time|how soon|deadline)\b.*\b(?:submit|request|apply)\b', query)


def _unknown_place(query: str, source: set[str], vocabulary: Collection[str]) -> bool:
    """Do not apply a local amount to a destination absent from the handbook."""
    locations = RIYAL.sub('sar', query)
    for match in re.finditer(r'\b(in|to|from|for|during|في|الي)\s+(\w+)\b', locations):
        prep, word = match.groups()
        if word in {'sar', 'one', 'each', 'every', 'per', 'exactly'} or word.isdecimal() or all(t in vocabulary for t in tokenize(word, True)):
            continue
        if prep == 'في' and period_forms(set(tokenize(word, True))) & source:
            continue
        # "For" can introduce an expense followed by its own context, as in
        # "for lodging on domestic trips". Check the context in the passage.
        if prep == 'for':
            context = re.match(r'\s+(?:on|in|during|while|when)\s+([^.!?]+)', locations[match.end():])
            if context and source.intersection(tokenize(context[1], True)):
                continue
        return True
    return False


def _cost_terms(words: set[str]) -> set[str]:
    """Match prepositions attached to named charges without changing retrieval tokens."""
    return words | {w[len(prefix):] for w in words for prefix in ('ل', 'لل', 'ب', 'بال')
                    if w.startswith(prefix) and w[len(prefix):] in _COST}


def detail_gap(query: str, terms: set[str], doc: dict, arabic: bool, vocabulary: Collection[str]) -> str | None:
    """Check for a missing detail in the language of the displayed excerpt."""
    title = set(tokenize(doc['title_ar' if arabic else 'title'], True))
    text = normalize(doc['text_ar' if arabic else 'text_en'])
    facts = [c.strip() for c in re.split(r'\.(?=\s|$)|[;؛\n]', text)
             if c.strip() and not _DISCLAIMER.search(c)]
    body = ' '.join(facts)
    source = title | set(tokenize(body, True))
    # Check each explicit question separately. A match for one topic does
    # not establish support for another question joined with "and".
    clauses = _SECOND_QUESTION.split(query)
    if len(clauses) > 1:
        context = set(tokenize(doc['text'], True))
        for index, clause in enumerate(clauses):
            # A pronoun can refer to the preceding topic. The duration and
            # action checks below still apply to the whole question.
            if index and (requested_duration(clause) or _DURATION.search(clause)) and re.search(
                    r'\b(?:it|they|this|that|i|we|their|عندي|لدي|عندنا|معي|معنا)\b', clause):
                continue
            if index and count_pronoun(clause, query):
                # The named item and its quantity are checked together below.
                continue
            clause_terms = set(tokenize(clause, True))
            clause_terms.update(alternatives(clause, clause_terms, vocabulary))
            if len(clause_terms & context) < min(2, len(clause_terms)):
                return 'partial_question'
    text_terms = set(tokenize(text, True))
    referral = (asks_for_contact(query) or re.search(r'\b(?:email address|(?:ال)?ايميل|عنوان البريد)\b', query)) and _CONTACT.search(body)
    if terms & (text_terms - source) - {'rate'} and not referral:
        return 'only_in_disclaimer'
    if _asks_for_officeholder(query) or _missing_field(query, source, facts):
        return 'missing_field'
    if any(kind.search(query) and not kind.search(body) for kind in _WORKER_STATUS + _WORKER_TYPES):
        return 'unknown_qualifier'
    # In an employment status, "time" does not ask for a duration.
    focus = question_focus(query)
    timing = requested_duration(focus)
    counted = count_target(focus)
    duration = timing or (not counted and _UNIT.search(focus))
    # In a role question, the unit can describe leave already requested.
    if (not timing and _REFERRAL.search(focus) and re.search(r'\b(?:days?|weeks?|months?) off\b', focus)
            and re.search(r'\b(?:confirm\w*|coverage|review\w*|approv\w*)\b', focus)):
        duration = False
    # Both halves identify the topic in a mixed-language question. Units
    # and requested facts must still occur in the displayed paragraph.
    topic = set(tokenize(doc['text'], True)) if arabic and re.search('[a-z]', query) else source
    if duration and len(terms) > 1 and not any(
            not (_UNIT.fullmatch(t) or _DURATION.fullmatch(t)) for t in terms & topic):
        return 'time_word_only'
    if timing and not _UNIT.search(body):
        return 'missing_duration'
    # A deadline can only support the operation it describes. Look for
    # English infinitives and common Arabic verbal nouns after a duration.
    task = re.search(r'\btakes? to (\w+)\b|\b(?:ال)?مده (?:ال)?(است\w{3,}|ت\w{2}ي\w+)\b', query)
    if duration and task:
        action = task[1] or task[2]
        if action not in topic and not inflected_overlap({action}, topic):
            return 'missing_action'
    # A number for one kind of charge cannot establish a different one.
    pay_referral = referral and 'pay' in text_terms - source and not title.isdisjoint(terms)
    asks_pay = re.search(r'\b(?:my|our|your|their)\s+pay\b', query) and 'pay' not in text_terms
    if not pay_referral and (_PAYROLL.search(query) or asks_pay) and not _PAYROLL.search(text if referral else body):
        return 'missing_charge'
    if _DEDUCTION.search(query) and not _DEDUCTION.search(body):
        return 'missing_charge'
    # A request for approval to pay a fee differs from a request for the fee.
    cost_terms = _cost_terms(terms)
    cost_source = _cost_terms(source)
    if (re.search(r'\b(?:what|which|whose) (?:\w+ ){0,2}approval\b|(?:اي|وش|ما) (?:نوع )?(?:ال)?موافقه\b', focus)
            and re.search(r'\b(?:course fees?|fees? for (?:the |a )?course|رسوم (?:ال)?دور(?:ه|ات))\b', focus)
            and not re.search(r'\b(?:amount|how much|price|cost|كم|مبلغ)\b', query)
            and any(re.search(r'\bpaid courses?\b.{0,40}\bapproval\b|(?:ال)?دور(?:ه|ات) المدفوعه.{0,40}موافقه', c)
                    for c in facts)):
        cost_terms -= {'fee', 'fees', 'رسوم'}
    if cost_terms & {'fee', 'fees', 'رسوم'} and 'course' in subjects(focus):
        if not any('course' in subjects(c) and _cost_terms(set(tokenize(c, True))) & {'fee', 'fees', 'رسوم'}
                   and (not _LIMIT.search(focus) or _MONEY.search(c)) for c in facts):
            return 'missing_charge'
    # A requirement to use an item is silent on who pays for it.
    if re.search(r'\b(?:charge(?:s|d)? (?:me|us|the|for|to)|pay for (?:a|an|the|my)|'
                 r'(?:ادفع|ندفع) (?:مقابل|ثمن|سعر))\b', focus) and not pay_referral:
        objects = subjects(focus)
        item = re.search(r'\b(?:badges?|replace(?:ments?)?)\b', focus)
        if item:
            objects = {'badge' if item[0].startswith('badge') else 'replacement'}
        if not any(re.search(r'\b(?:fees?|charges?|free|pays?|costs?|رسوم|مجانا|يدفع|تكلفه)\b', c)
                   and (not objects or objects & concepts(c)) for c in facts):
            return 'missing_charge'
    if any(cost_terms & group and not cost_source & group for group in _CHARGES):
        return 'missing_charge'
    # Amounts mentioned in a condition (e.g. inconsistent invoice amounts)
    # are distinct from questions asking for a specific sum.
    if _AMOUNT.search(query) and not _MONEY.search(body):
        return 'missing_amount'
    if _LIMIT.search(query) and not counted and not (_NUMBER.search(body) or _LIMIT.search(body) or _UNIT.search(body)):
        return 'missing_limit'
    if not _MONEY.search(body):
        if (('how much' in query and not timing) or (_COST & (cost_terms - cost_source))
                or (_LIMIT.search(query) and cost_terms & _FINANCIAL)):
            return 'missing_amount'
    if gap := clause_gap(query, facts):
        return gap
    asks_documents = terms & {'مستندات', 'اوراق', 'documents'} or _ASKS_LIST.search(query)
    if asks_documents and re.search(r'\b(?:ل?تسجيل|onboarding)\b', query):
        if not re.search(r'\b(?:copy|agreement|documents?|forms?|نسخه|اتفاقيه|(?:ال)?مستندات|(?:ال)?اوراق)\b', body):
            return 'missing_field'
    if gap := subject_gap(query, normalize(doc['title_ar' if arabic else 'title']), text, facts):
        return gap
    # A date can identify an event whose actor is requested.
    dated_role = (not timing and _REFERRAL.search(focus) and re.search(
        r'\bon (?:the |my |our )?(?:first|second|third|last|next|\d+(?:st|nd|rd|th)) (?:day|week|month)\b|'
        r'\bفي (?:اليوم|الاسبوع|الشهر) (?:الاول|الثاني|الاخير|التالي)\b', focus))
    if duration and not dated_role and _notice_only(focus, body):
        return 'notice_period_only'
    if counted:
        if gap := count_gap(focus, facts, counted):
            return gap
    elif re.search(r'\b(?:how many|[وب]?كم|ل?عدد)\b', query):
        values = re.sub(r'\d+ (?:business )?' + _UNIT.pattern, '', body)
        if not (duration and _UNIT.search(body)) and not _NUMBER.search(values):
            return 'missing_quantity'
    # A booking approval question can retrieve a paragraph that also lists
    # a hotel cap. Keep the destination check for every rate or cost request.
    booking = (domestic_booking(query) and re.search(r'\b(?:approval|approve\w*|موافقه|الموافقه|يوافق)\b', query)
               and not (_MONEY.search(query) or _AMOUNT.search(query) or _LIMIT.search(query)
                        or terms & _FINANCIAL or re.search(r'\b(?:كم|how much|rate|تعويض|بدل)\b', query)))
    if _MONEY.search(body) and not booking and _unknown_place(numeric_form(query), source, vocabulary):
        return 'unknown_qualifier'
    # Do not transfer a familiar operation to a different subject.
    action = re.search(r'\b(?:can|may) (?:i|we) (\w{4,})\b', query)
    if action and action[1] not in {'take', 'make', 'have', 'need'} and action[1] in vocabulary and not any(
            t.startswith(action[1].removesuffix('e').removesuffix('y')) for t in source):
        return 'missing_action'
    # Keep partial matches supported by the title or an inflected second term.
    if len(terms) >= 4 and len(terms & source) == 1 and not (terms & title):
        if not any(len(q) >= 4 and (q.startswith(t) or q.endswith(t) or t.startswith(q))
                   for q in terms for t in (title if q in source else source) if len(t) >= 4):
            return 'incidental_match'
    return None


def select_hybrid(candidates: list[dict], query: str, terms: set[str], arabic: bool,
                  vocabulary: Collection[str], guards: list[str],
                  expanded: set[str] | None = None) -> list[dict]:
    """Filter retrieved passages without changing their original ranks or scores."""
    title_key, text_key = ('title_ar', 'text_ar') if arabic else ('title', 'text_en')
    selected = []
    leader_hits = 0
    counted = count_target(question_focus(query))
    selected_terms = set()
    rejected_topic = set()
    asks_list = terms & {'documents', 'requirements', 'items', 'steps', 'checklist', 'مستندات', 'اوراق', 'متطلبات', 'خطوات'}
    asks_list = asks_list or _ASKS_LIST.search(query)
    for doc in candidates:
        indexed = set(tokenize(doc['text'], True))
        literal = len(terms & indexed)
        extra_terms = (expanded or set()) & indexed
        if expanded and len(extra_terms) + literal < 2:
            continue
        # A complete topic title can recover a document list when the leader
        # only mentions the process as a prerequisite.
        title = set(tokenize(doc[title_key], True))
        names_topic = bool(asks_list) and len(title) >= 2 and all(
            t in terms or inflected_overlap({t}, terms) for t in title)
        required = max((len(terms) + 3) // 4, 0 if selected or names_topic else leader_hits)
        needs_variant = literal + len(extra_terms) < required
        if needs_variant:
            extra = inflected_overlap(terms, set(tokenize(doc[text_key], True)))
            if not literal or literal + len(extra) < required:
                if doc['rank'] == 1:
                    guards.append('insufficient_evidence')
                    return []
                continue
        if doc['rank'] == 1:
            leader_hits = literal
        if rejected_topic and not rejected_topic.intersection(indexed):
            continue
        # A second limit on the same unit can belong to another item.
        # Keep independently named policies and complementary matches.
        if counted and selected and not title.intersection(terms) and (terms & indexed) < selected_terms:
            continue
        gap = detail_gap(query, terms | extra_terms, doc, arabic, vocabulary)
        if gap:
            if not selected:
                guards.append(gap)
                if gap == 'notice_period_only':
                    rejected_topic = terms.intersection(tokenize(doc[title_key], True))
            continue
        if not selected:
            selected_terms = terms & indexed
        selected.append((doc, needs_variant, names_topic))
    if selected:
        if any(named for _, _, named in selected):
            selected.sort(key=lambda row: not row[2])
        first = selected[0][0]
        if (selected[0][2] and first['rank'] > 1) or first['fusion_rank'] > first['rank']:
            guards.append('topic_title_match')
        if selected[0][1]:
            guards.append('inflection_match')
    return [doc for doc, _, _ in selected]
