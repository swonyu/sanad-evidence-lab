# How Sanad retrieves evidence

## Following a question

The [HTTP server](../sanad/server.py) accepts a question of up to 1,000 characters and returns up to five candidate passages. The [engine](../sanad/engine.py) checks for a small set of instruction overrides and explicit topics missing from the fictional handbook. The first BM25 result must match at least a quarter of the processed query terms. Short questions can pass that threshold on a single generic word.

The [index](../sanad/retrieval.py) keeps the original Arabic and English text. The baseline ranks Unicode word tokens with BM25. The hybrid search normalizes Arabic diacritics, letter variants and a short list of colloquial words. For example, it maps `اللابتوب` to `جهاز` and `ضاع` to `فقدان`. It combines the ranks from Arabic-aware BM25 and character trigrams with weights of 0.7 and 0.3. A lexical match is required. The scores describe ranking, so they cannot be read as probabilities.

## Why a keyword hit can be withheld

The [hybrid checks](../sanad/details.py) apply the quarter threshold to each candidate. At least one processed query term must match a term in the bilingual source, including its titles. Distinct related forms can help reach the threshold. Examples include `report` and `reported`, or `بالريال` and `ريالاً`.

**Lexical token coverage** counts shared terms after each method processes the words. Hybrid processing includes Arabic normalization and vocabulary substitutions. A question about `اللابتوب` can therefore match `جهاز` without repeating the same spelling. Extra matches from word endings or currency variants appear in the trace as `inflection_match` and stay out of the percentage. The trace describes the first selected passage, or the original leading candidate when the search withholds the result.

The checks distinguish a notice period from time off, a price from a telephone number, and an invoice procedure from a request for a specific amount. A disclaimer about missing information can still direct a reader to a named contact. For mixed-language questions, both halves of a source can identify the topic. Checks for amounts and time units use the language of the returned excerpt.

If the first result fails a detail check, its replacement needs at least as many matching terms, including applicable word variants. For document lists, a complete multiword title match can move a policy ahead of a passing reference to the same topic. The browser numbers selected passages in display order. The score and `rank` field retain their original retrieval values.

If the leading result falls short of the word threshold, the engine withholds the result. If it clears that threshold but the detail checks leave no eligible passage, the response has `status: abstained`, an empty `citations` list and a separate `related_sources` list with identifiers, titles, versions, hashes and original ranks. These links let readers inspect the raw hits. The optional selector is skipped. The evaluation counts only selected passages.

For an amount tied to a location, the checks look for words absent from the handbook after a preposition. A phrase such as “for lodging on domestic trips” describes an expense and gives its own travel context. Sanad checks that context against the source without relying on capitalization. It has no map or place-name dictionary and can still confuse an expense with a destination.

These lexical rules can mistake one deadline for another. A question about review time for damaged shipments still retrieves the deadline for reporting damage. A valid paraphrase can also fail because it uses words missing from the source. For questions joined with a second question word or a question mark, the hybrid check looks for overlap with each part. It can miss compound requests or decline two questions that need separate policies.

## Verifying a passage

The source ID, version and SHA-256 digest identify a particular record in the loaded collection. The browser checks that the server is still using the same collection as the original query. Changing the supplied digest makes verification fail. A successful check confirms content identity only. The person reading the passage still needs to decide whether it answers the question.

## Local services and data

The server listens on the loopback interface. The demo has no user accounts, tenant isolation or remote hosting configuration. The default retrieval path uses the bundled policies. The status endpoint checks for Ollama on `127.0.0.1:11434` and inspects local model metadata when available. The optional selector sends the question and candidate excerpts to that local service. It can abstain or select a known source. An invalid response or timeout falls back to the excerpt with a visible reason.

Sanad does not save interactive questions. The optional model service has its own logging configuration. Evaluation writes use the bundled synthetic cases. The loader checks the dataset, corpus and relevant implementation hashes before displaying a saved report.

## Local API

- `GET /api/documents` lists the loaded handbook and its fingerprint.
- `POST /api/query` accepts JSON such as `{"question":"How soon should I report a stolen company device?","generate":false}`.
- `POST /api/compare` runs the baseline and hybrid search with the same question.
- `POST /api/verify-citation` checks `source_id`, `version` and `source_sha256`.
- `GET /api/evaluation` reads the saved report. `POST /api/evaluate` regenerates it from the synthetic cases.

Send JSON requests with the `application/json` content type. The server limits bodies to 8 KiB. The local demo is intended for one computer.
