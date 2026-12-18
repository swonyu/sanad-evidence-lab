"""Inspectable lexical retrieval. No embeddings or learned semantic claims."""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from types import MappingProxyType

from .text import WORDS, normalize
from .validation import strict_json_loads
from .vocabulary import subjects

ROOT = Path(__file__).resolve().parent.parent
STOP = set('a an the is are was were i my me we our what how who when can do does did should would of for to in on at and or with from by be as it this that many much am per about company policy please ما ماذا كيف متى من في على عن الي الى هل كم هو هي هذا هذه أن ان لا او أو و انا لي لنا التي الذي عند بعد قبل خلال مدة يوجد عمل شهريا'.split())
# A small, public, domain-specific rewrite list. It is not a language model.
ALIASES = {'ضاع':'فقدان', 'ضايع':'فقدان', 'ضاعت':'فقدان', 'لابتوب':'جهاز', 'اللابتوب':'جهاز', 'جهازي':'جهاز', 'اسوي':'ابلغ', 'وش':'', 'نرد':'شكوى'}


def tokenize(text: str, arabic_aware: bool = False) -> list[str]:
    text = normalize(text) if arabic_aware else unicodedata.normalize('NFKC', text).lower()
    tokens = WORDS.findall(text)
    if arabic_aware:
        alias = {normalize(k): normalize(v) for k, v in ALIASES.items()}
        tokens = [alias.get(t, t) for t in tokens]
        tokens = [t[2:] if t.startswith('ال') and len(t) > 4 else t for t in tokens]
    stop = {normalize(s) for s in STOP} if arabic_aware else STOP
    return [t for t in tokens if len(t) > 1 and t not in stop]


def _heading_words(text: str) -> set[str]:
    """Keep words normally dropped from titles such as الوصول عن بعد."""
    return {t[2:] if t.startswith('ال') and len(t) > 4 else t
            for t in WORDS.findall(normalize(text))}


def trigrams(text: str) -> Counter:
    # Word-local grams avoid accidental matches across boundaries.
    result = Counter()
    for token in tokenize(text, True):
        word = f' {token} '
        result.update(word[i:i + 3] for i in range(len(word) - 2))
    return result


class BM25:
    def __init__(self, documents: list[str], arabic_aware: bool = False):
        self.aware = arabic_aware
        self.counts = [Counter(tokenize(d, arabic_aware)) for d in documents]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / max(len(documents), 1)
        df = Counter(t for c in self.counts for t in c)
        self.idf = {t: math.log(1 + (len(documents) - n + .5) / (n + .5)) for t, n in df.items()}

    def score(self, query: str) -> list[float]:
        result = []
        for counts, length in zip(self.counts, self.lengths, strict=True):
            value = 0.0
            for token in sorted(set(tokenize(query, self.aware))):
                freq = counts.get(token, 0)
                denominator = freq + 1.5 * (1 - .75 + .75 * length / (self.average or 1))
                value += self.idf.get(token, 0) * freq * 2.5 / denominator
            result.append(value)
        return result


SOURCE_FIELDS = ['id', 'title', 'title_ar', 'section', 'language', 'version', 'text', 'text_en', 'text_ar', 'synthetic']


def source_fingerprint(document: dict) -> str:
    canonical = json.dumps({key: document[key] for key in SOURCE_FIELDS}, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


class EvidenceIndex:
    def __init__(self, path: Path | None = None):
        source = path or ROOT / 'data' / 'corpus.json'
        self.source_path = source
        with source.open('rb') as stream:
            raw = stream.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('Corpus exceeds the two-megabyte input limit')
        data = strict_json_loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get('name'), str) or not data['name'].strip() or len(data['name']) > 200 or data.get('synthetic') is not True:
            raise ValueError('Corpus metadata must name the synthetic source')
        documents = data.get('documents')
        if not isinstance(documents, list) or not 1 <= len(documents) <= 1000:
            raise ValueError('Corpus must contain 1 to 1000 documents')
        required = ['id', 'title', 'title_ar', 'section', 'language', 'version', 'text', 'text_en', 'text_ar']
        limits = {'id': 40, 'title': 500, 'title_ar': 500, 'section': 200, 'language': 50, 'version': 100, 'text': 20000, 'text_en': 20000, 'text_ar': 20000}
        for document in documents:
            if not isinstance(document, dict) or any(not isinstance(document.get(key), str) or not document[key].strip() for key in required):
                raise ValueError('Every source field must be a nonempty string')
            if set(document) != set(SOURCE_FIELDS) or any(len(document[key]) > bound for key, bound in limits.items()):
                raise ValueError('Source fields exceed the declared schema or size budgets')
            if not re.fullmatch(r'[A-Z][A-Z0-9-]{1,39}', document['id']) or document.get('synthetic') is not True:
                raise ValueError('Invalid source identifier or synthetic-data marker')
            canonical_text = f"{document['title']}\n{document['text_en']}\n\n{document['title_ar']}\n{document['text_ar']}"
            if document['text'] != canonical_text:
                raise ValueError('Source text must contain exactly the complete declared bilingual paragraphs')
        if len({d['id'] for d in documents}) != len(documents):
            raise ValueError('Source identifiers must be unique')
        self.name = data['name']
        self.fingerprint = hashlib.sha256(raw).hexdigest()
        self._documents = tuple(MappingProxyType({**document, 'source_sha256': source_fingerprint(document)}) for document in documents)
        content = [f"{d['title']} {d['title_ar']} {d['text']}" for d in self._documents]
        self._headings = [
            [(_heading_words(d[title]), subjects(normalize(d[title] + ' ' + d[body])))
             for title, body in (('title', 'text_en'), ('title_ar', 'text_ar'))]
            for d in self._documents
        ]
        self.baseline = BM25(content)
        self.aware = BM25(content, arabic_aware=True)
        grams = [trigrams(d) for d in content]
        df = Counter(t for c in grams for t in c)
        self.gram_idf = {t: math.log((1 + len(grams)) / (1 + n)) + 1 for t, n in df.items()}
        self.vectors = [{g: (1 + math.log(n)) * self.gram_idf[g] for g, n in c.items()} for c in grams]
        self.norms = [math.sqrt(sum(w * w for w in v.values())) for v in self.vectors]

    @property
    def documents(self) -> list[dict]:
        """Defensive source records; callers cannot mutate indexed evidence or its hashes."""
        return [dict(document) for document in self._documents]

    def retrieve(self, question: str, algorithm: str = 'hybrid', top_k: int = 3, *,
                 title_aware: bool = True) -> list[dict]:
        """Rank before the cutoff. Disable title preference to replay unmodified fusion."""
        if algorithm not in {'bm25', 'hybrid'}:
            raise ValueError('Unknown retrieval algorithm')
        if type(title_aware) is not bool:
            raise ValueError('title_aware must be boolean')
        if type(top_k) is not int or not 1 <= top_k <= 5:
            raise ValueError('top_k must be an integer from 1 to 5')
        lexical = (self.baseline if algorithm == 'bm25' else self.aware).score(question)
        if algorithm == 'bm25':
            scores = lexical
        else:
            query_vector = {g: (1 + math.log(n)) * self.gram_idf[g] for g, n in trigrams(question).items() if g in self.gram_idf}
            qnorm = math.sqrt(sum(w * w for w in query_vector.values()))
            cosine = [sum(qw * v.get(g, 0) for g, qw in query_vector.items()) / (qnorm * norm) if qnorm and norm else 0 for v, norm in zip(self.vectors, self.norms, strict=True)]
            fused = defaultdict(float)
            for weight, channel in [(0.7, lexical), (0.3, cosine)]:
                ranked = sorted(range(len(channel)), key=lambda i: (-channel[i], self._documents[i]['id']))
                for rank, i in enumerate(ranked, 1):
                    if channel[i] > 0:
                        fused[i] += weight / (20 + rank)
            # Char similarity can rerank lexical matches, but cannot justify answers alone.
            scores = [fused[i] if lexical[i] > 0 else 0 for i in range(len(self._documents))]
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], self._documents[i]['id']))
        order = [i for i in order if scores[i] > 0]
        fusion_rank = {i: rank for rank, i in enumerate(order, 1)} if algorithm == 'hybrid' else {}
        if title_aware and algorithm == 'hybrid':
            words = _heading_words(question)
            asked = subjects(normalize(question))
            # A heading can identify a policy more precisely than a passing
            # mention. Keep fusion order within each group. An extra subject
            # (e.g. invoice approval) must occur in the same language.
            def names_policy(i: int) -> bool:
                return any(len(title) >= 2 and title <= words and asked <= topics
                           for title, topics in self._headings[i])

            order.sort(key=names_policy, reverse=True)
        return [{**self._documents[i], 'score': round(scores[i], 6), 'lexical_score': round(lexical[i], 6),
                 'rank': rank, **({'fusion_rank': fusion_rank[i]} if fusion_rank else {})}
                for rank, i in enumerate(order[:top_k], 1)]

    def verify_citation(self, source_id: str, version: str, digest: str) -> dict:
        if not isinstance(source_id, str) or not isinstance(version, str) or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', digest) or len(source_id) > 40 or len(version) > 100:
            raise ValueError('Citation requires a source ID, version and 64-character SHA-256')
        document = next((d for d in self._documents if d['id'] == source_id), None)
        matches = bool(document and document['version'] == version and document['source_sha256'] == digest.lower())
        return {'verified': matches, 'source_id': source_id, 'scope': 'loaded_corpus_snapshot', 'corpus_fingerprint': self.fingerprint,
                'reason': 'matched_id_version_and_source_hash' if matches else 'unknown_source' if document is None else 'version_or_hash_mismatch',
                'note': 'An integrity match is not a signature, authenticity guarantee, or evidence of answer relevance.'}
