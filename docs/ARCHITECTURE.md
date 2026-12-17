# How Sanad retrieves evidence

## Following a question

The [HTTP server](../sanad/server.py) accepts a question of up to 1,000 characters and returns up to five candidate passages. The [engine](../sanad/engine.py) checks for a small set of instruction overrides and explicit topics missing from the fictional handbook. A source must share at least a quarter of the processed query terms for a match to appear. Short questions can pass that threshold on a single generic word.

The [index](../sanad/retrieval.py) keeps the original Arabic and English text. The baseline ranks Unicode word tokens with BM25. The hybrid search normalizes Arabic diacritics, letter variants and a short list of colloquial words. For example, it maps `اللابتوب` to `جهاز` and `ضاع` to `فقدان`. It combines the ranks from Arabic-aware BM25 and character trigrams with weights of 0.7 and 0.3. A lexical match is required. The scores describe ranking, so they cannot be read as probabilities.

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
