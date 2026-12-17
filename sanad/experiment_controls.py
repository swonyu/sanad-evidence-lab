"""Derived single-language retrieval controls; no new corpus or quality claims."""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from types import SimpleNamespace

from .retrieval import BM25, trigrams


def single_language_index(index, source_language: str):
    if source_language not in {'ar', 'en'}:
        raise ValueError('Source language must be ar or en')
    title = 'title_ar' if source_language == 'ar' else 'title'
    texts = [f"{doc[title]} {doc[f'text_{source_language}']}" for doc in index.documents]
    grams = [trigrams(text) for text in texts]
    df = Counter(term for counts in grams for term in counts)
    idf = {term: math.log((1 + len(grams)) / (1 + count)) + 1 for term, count in df.items()}
    vectors = [{term: (1 + math.log(count)) * idf[term] for term, count in counts.items()} for counts in grams]
    identity = [{'id': doc['id'], 'indexed_text': text} for doc, text in zip(index.documents, texts, strict=True)]
    return SimpleNamespace(documents=index.documents, baseline=BM25(texts), aware=BM25(texts, arabic_aware=True),
                           gram_idf=idf, vectors=vectors, norms=[math.sqrt(sum(w * w for w in vector.values())) for vector in vectors],
                           indexed_texts=texts, source_language=source_language,
                           projection_sha256=hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest())


def document_clusters(results: list[dict], document_ids: list[str]) -> dict:
    output = []
    for method in results:
        unique = [row for row in method['cases'] if len(row['expected_ids']) == 1]
        groups = {}
        for doc in document_ids:
            rows = [row for row in unique if row['expected_ids'][0] == doc]
            passed = sum(row['expected_rank'] is not None and row['expected_rank'] <= 3 for row in rows)
            if rows:
                groups[doc] = {'cases': len(rows), 'retrieved_at_3': passed, 'recall_at_3': round(passed / len(rows), 6),
                               'case_ids': [row['id'] for row in rows]}
        output.append({'method': method['method'], 'by_document': groups,
                       'document_weighted_recall_at_3': round(sum(g['retrieved_at_3'] / g['cases'] for g in groups.values()) / len(groups), 6) if groups else None,
                       'covered_documents': len(groups), 'unrepresented_document_ids': [doc for doc in document_ids if doc not in groups],
                       'excluded_multiple_expected_ids': [row['id'] for row in method['cases'] if len(row['expected_ids']) != 1]})
    return {'meaning': 'Equal-weight descriptive source clusters, not independent sampling or a confidence estimate. Multi-source cases excluded explicitly.',
            'corpus_documents': len(document_ids), 'methods': output}
