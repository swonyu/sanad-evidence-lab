"""Check what is being counted in the language of the excerpt."""
from __future__ import annotations

import re

from .text import WORDS

UNIT = re.compile(
    r'\b(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?|'
    r'(?:ال)?(?:ثانيه|ثواني?|دقيقه|دقائق|ساعه|ساعتين|ساعات|يوما?|يومين|ايام|اسبوع|اسابيع|شهرا?|اشهر|سنه|سنوات)|'
    r'[لب]?(?:ساعت|دقيقت|ثانيت|يوم|اسبوع|شهر)(?:ين|ان|ي(?= عمل\b)))\b')
_NUMBER = re.compile(
    r'\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|'
    r'واحد[اه]?|اثن(?:ان|ين)|(?:ثلاث|اربع|خمس|ست|سبع|ثمان|تسع|عشر)ه?)\b')
_EN_COUNT = re.compile(
    r'\b(?:how many|(?:maximum |minimum |total )?number of) '
    r'(?:(?!(?:of|can|do|are|will|must|should|in|for)\b)\w+ ){0,3}?((?!\w*ss\b)\w+s|people|children)\b')
# “Word limit” and “length in meters” ask for quantities too.
_EN_LIMIT = re.compile(r'\b(?:word|character|line|page|item|file|person|ticket|visit|entry|session) (?=limit|count|cap)')
_MEASURE = re.compile(
    r'\b(capacity|size|length|width|height|depth|weight|volume|distance|diameter|temperature|resolution) '
    r'(?:measured )?in (\w+)\b')
_AR_MEASURE = re.compile(
    r'\b(?:كم|ما|وش) (?:ال)?(عرض|طول|ارتفاع|عمق|قطر|حجم|سعه|وزن|مساحه|مقاس)\b'
    r'[^؟?.]{0,100}?\bبال((?:ملي|سنتي|كيلو)?متر|(?:كيلو)?غرام|(?:ملي)?لتر)\b')
# The unit alone cannot distinguish two axes, e.g. height and width.
_DIMENSIONS = {
    'width': r'width|wide', 'height': r'height|high|tall', 'length': r'length|long',
    'depth': r'depth|deep', 'diameter': 'diameter', 'thickness': r'thickness|thick',
    'عرض': r'(?:ب|يبلغ )?عرض(?:ه|ها)?', 'ارتفاع': r'(?:ب)?ارتفاع(?:ه|ها)?',
    'طول': r'(?:ب)?طول(?:ه|ها)?', 'عمق': r'(?:ب)?عمق(?:ه|ها)?', 'قطر': r'(?:ب)?قطر(?:ه|ها)?',
}
# "How high" and "how long" can ask for a price or a time.
DIMENSION_QUESTION = re.compile(r'\bhow (wide|tall|deep|thick)\b')
_LENGTH = (
    rf'(?:\d+(?:\.\d+)?|{_NUMBER.pattern})[ -]*'
    r'(?:mm|cm|m|km|ft|inches|inch|feet|foot|pixels?|(?:milli|centi|kilo)?met(?:er|re)s?)\b')
_AR_COUNT = re.compile(r'\b[وب]?كم (?:عدد )?(\w+)')
# These introduce an amount, a duration, or a clause rather than a count noun.
_AR_OTHER = set(
    'من مده وقت مهله معي معانا معنا لدي عندي عندنا لي لازم اقدر استطيع يستغرق تستغرق '
    'اقصي اعلي حد اقل ادني قيمه رصيد سعر تكلفه رسوم غرامه ميزانيه بدل تعويض مبلغ سقف '
    'ادفع تدفع تدفعون يعوضوني تتحمل تبلغ يبدا ينتهي ريال ريالا كيلومتر'.split())
_PRONOUN = re.compile(r'\bوكم عدد(?:ها|هم|ه)\s*[؟?]?$')
_KIND = re.compile(r'\b(?:ال)?(?:نوع|انواع|طراز|مواصفات) (\w+)\b')
_ACTION = re.compile(
    r'\b(?:can|will|may|does|do|must|should) (?:(?:the|a|an|my|our|each) )?'
    r'(?:\w+ ){1,4}?(\w+(?: out)?)(?= (?:in|on|for|at|over|per|each|every|during)\b|[?]?$)')
# One period cannot stand in for a different one.
_PERIODS = tuple(
    re.compile(rf'\b(?:(?:per|each|every|a|in a) (?:calendar )?{en}|{adverb}|(?:كل |في ال|لكل ){ar})\b')
    for en, adverb, ar in (('day', 'daily|يوميا', 'يوم'), ('week', 'weekly|اسبوعيا', 'اسبوع'),
                           ('month', 'monthly|شهريا', 'شهر'), ('year', 'yearly|annually|سنويا', 'سنه'))
)


def dimension_stated(adjective: str, item: str, clauses: list[str]) -> bool:
    """Require a physical unit on the requested item and axis, even if the question omits it."""
    if not item:
        return False
    axis, forms = next((axis, forms) for axis, forms in _DIMENSIONS.items()
                       if re.fullmatch(forms, adjective))
    value = rf'(?:(?:at least|at most|exactly|up to|(?:no|not) (?:more|less) than) )?{_LENGTH}'
    predicate = r'(?:is|are|measures?|must be|should be) '
    stated = re.compile(
        rf'\b(?:{item} {predicate}{value}[ -](?:{forms})|'
        rf'{value}[ -](?:{forms}) {item}|'
        rf'{axis} of (?:the )?{item} {predicate}{value}|'
        rf'{item} (?:has |have )?(?:a )?{axis} (?:of |is )?{value})\b')
    return any(stated.search(c) for c in clauses)


def asks_width(query: str, start: int) -> bool:
    """Distinguish عرض with a length unit from a request for a quote."""
    match = _AR_MEASURE.match(query, start)
    return bool(match and match[1] == 'عرض' and not re.search(r'\b(?:سعر|اسعار|مكتوب\w*)\b', match[0]))


def requested_unit(query: str) -> str | None:
    """An explicit unit can convey a measurement without its label."""
    match = _MEASURE.search(query) or _AR_MEASURE.search(query)
    return match[2] if match else None


def count_target(query: str) -> str | None:
    """Recognize a plural English head or the noun after Arabic كم."""
    if match := _EN_COUNT.search(query):
        noun = match[1]
    elif unit := requested_unit(query):
        noun = unit
    elif match := _EN_LIMIT.search(query):
        noun = match[0].strip()
    elif match := _AR_COUNT.search(query):
        noun = match[1].removeprefix('ال')
        if _PRONOUN.search(query) and (kind := _KIND.search(query)):
            noun = kind[1].removeprefix('ال')
        if noun in _AR_OTHER:
            return None
    else:
        return None
    return None if UNIT.fullmatch(noun) else noun


def count_pronoun(clause: str, query: str) -> bool:
    """Resolve a second question about the count of a previously named item."""
    return bool(_PRONOUN.fullmatch('و' + clause.strip()) and _KIND.search(query))


def _counted_english(noun: str, clause: str) -> bool:
    if noun == 'times':
        return bool(re.search(r'\b(?:once|twice|thrice)\b|' + _NUMBER.pattern + r' times\b', clause))
    singular = {'people': 'person', 'children': 'child', 'entries': 'entry'}.get(noun, noun.removesuffix('s'))
    forms = {noun, singular, singular + 's'}
    if singular == 'entry':
        forms.add('entries')
    # An intervening time unit, currency or preposition closes the quantity.
    words = WORDS.findall(clause)
    for i, token in enumerate(words):
        if not _NUMBER.fullmatch(token):
            continue
        for word in words[i + 1:i + 5]:
            if word in forms:
                return True
            if (UNIT.fullmatch(word) or word.endswith('s') and not word.endswith('ss')
                    or word in {'per', 'each', 'for', 'of', 'and', 'in', 'at', 'or', 'to', 'sar'}):
                break
    return False


def arabic_duals(noun: str) -> set[str]:
    """A dual can express both the requested item and its count."""
    if noun.endswith('ه'):
        return {noun[:-1] + ending for ending in ('تان', 'تين')}
    stem = noun.removesuffix('ات')
    return {stem + ending for ending in ('ان', 'ين', 'تان', 'تين')}


def _counted_arabic(noun: str, clause: str, needs_kind: bool) -> bool:
    # Keep the noun attached to its number. A dual ending on a different
    # word, or a definite plural ending in ين, cannot supply the count.
    stem = noun.removesuffix('ات').removesuffix('ه')
    dual = arabic_duals(noun)
    forms = {noun, stem, stem + 'ه', stem + 'ات', stem + 'ا'}
    # A few productive broken-plural patterns, e.g. بيت / أبيات.
    if len(stem) == 3 and stem[1] in 'يو':
        forms.add('ا' + stem[:2] + 'ا' + stem[2])
    if noun.endswith('اه'):
        forms.add(noun[:-2])
    # A labelled total can follow a short qualifier, e.g. عدد الفروع في المدينة ٤.
    if not needs_kind and re.search(rf'\bعدد (?:ال)?{noun} (?:\w+ ){{0,4}}{_NUMBER.pattern}$', clause):
        return True
    words = WORDS.findall(clause)
    for i, word in enumerate(words):
        item = word
        for prefix in ('و', 'ل', 'ب'):
            if item.startswith(prefix) and not noun.startswith(prefix):
                item = item[1:]
        following = words[i + 1:i + 2]
        if item not in dual:
            if item not in forms:
                continue
            if not i or not _NUMBER.fullmatch(words[i - 1]):
                if not following or not following[0].startswith('واحد'):
                    continue
                following = words[i + 2:i + 3]
        if not needs_kind or (following and following[0] not in {'في', 'من', 'لكل', 'كل', 'فقط', 'علي'}):
            return True
    return False


def count_gap(query: str, clauses: list[str], noun: str) -> str | None:
    """A per-person allowance does not establish a total or an output count."""
    # Procurement checks already bind quotes to the price band and written form.
    if noun in {'quotes', 'quotations', 'عرض', 'عروض'}:
        return None
    if noun.isascii():
        matched = [c for c in clauses if _counted_english(noun, c)]
        if action := _ACTION.search(query):
            verb = action[1]
            if verb in {'check out', 'borrow'}:
                matched = [c for c in matched if re.search(r'\b(?:borrow\w*|check\w* out)\b', c)]
            elif verb not in {'have', 'get', 'be', 'use', 'need'}:
                stem = verb.removesuffix('e')
                matched = [c for c in matched if any(w.startswith(stem) for w in WORDS.findall(c))]
    else:
        matched = [c for c in clauses if _counted_arabic(noun, c, bool(_PRONOUN.search(query)))]
        if re.search(r'\b[اينت]ستعير\b', query):
            matched = [c for c in matched if re.search(r'\b(?:[اينت]ستعير|(?:ال)?(?:استعاره|اعاره))\b', c)]
            # Keep the noun's qualifier with the quantity. A loan limit on
            # one kind of item cannot supply the limit on another kind.
            kind = re.search(rf'\b{noun} (?:ال)?(\w+) (?:(?:اقدر|استطيع|يمكنني) )?[اينت]ستعير\b', query)
            if kind and kind[1] not in {'اقدر', 'استطيع', 'يمكنني'}:
                matched = [c for c in matched if re.search(rf'\b(?:ال|لل|ل)?{kind[1]}\b', c)]
    measure = _MEASURE.search(query) or _AR_MEASURE.search(query)
    if measure and (axis := _DIMENSIONS.get(measure[1])):
        matched = [c for c in matched if re.search(rf'\b(?:{axis})\b', c)]
    if not matched:
        return 'missing_quantity'
    if any(period.search(query) and not any(period.search(c) for c in matched) for period in _PERIODS):
        return 'missing_frequency'
    return None
