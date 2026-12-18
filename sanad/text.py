"""Unicode forms shared by retrieval and policy vocabulary."""
import re
import unicodedata

ARABIC_MARKS = re.compile(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]')
WORDS = re.compile(r'[^\W_]+', re.UNICODE)


def normalize(text: str) -> str:
    text = ARABIC_MARKS.sub('', unicodedata.normalize('NFKC', text)).replace('ـ', '')
    return text.lower().translate(str.maketrans({'أ':'ا', 'إ':'ا', 'آ':'ا', 'ٱ':'ا', 'ى':'ي', 'ة':'ه'}))
