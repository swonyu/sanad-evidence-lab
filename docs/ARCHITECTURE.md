# How Sanad retrieves evidence

## One policy, two questions

The [fictional handbook](../data/corpus.json) gives employees 60 minutes to report a missing device. It says nothing about a fine. Run this from the [project root](../README.md#try-it-locally) with Python 3.11 or newer. [`compare`](../sanad/engine.py#L250-L256) runs both methods on the same question with generation off.

```sh
python3 - <<'PY'
from sanad.engine import EvidenceEngine

engine = EvidenceEngine()
lost = engine.compare("وش اسوي لو اللابتوب ضاع؟")
fine = engine.compare("كم قيمة غرامة فقدان الجهاز؟")
for case in (lost, fine):
    for result in case["results"]:
        ids = [source["id"] for source in result["citations"]]
        print(result["algorithm"], result["status"], ids)

source = lost["results"][1]["citations"][0]
for digest in (source["source_sha256"], "0" * 64):
    check = engine.index.verify_citation(source["id"], source["version"], digest)
    print(check["verified"], check["reason"])
PY
```

```text
bm25 abstained []
hybrid evidence_found ['SEC-01']
bm25 evidence_found ['SEC-01']
hybrid abstained []
True matched_id_version_and_source_hash
False version_or_hash_mismatch
```

For **وش اسوي لو اللابتوب ضاع؟**, plain BM25 finds no matching terms. The [Arabic rules](../sanad/retrieval.py#L19-L36) turn `اللابتوب` into `جهاز` and `ضاع` into `فقدان`. Look at `lost["results"][1]["trace"]["matched_terms"]` to see all three matches.

For **كم قيمة غرامة فقدان الجهاز؟**, BM25 finds the device policy. Hybrid search finds it too, then the [charge check](../sanad/details.py#L205-L213) flags `missing_charge`. The [engine](../sanad/engine.py#L195-L206) puts `SEC-01` in `related_sources` and leaves `citations` empty. A client can still link to that policy for inspection. The [comparison tests](../tests/test_compare.py#L48-L65) check that the excerpt stays out of the answer.

The last two lines check the same citation with its original hash and then 64 zeroes. Only the first matches. If a real check fails after the handbook changes, run the question again and review the new passage before citing it.

## Following a question

The [HTTP server](../sanad/server.py) accepts a question of up to 1,000 characters and returns up to five candidate passages. The [engine](../sanad/engine.py) checks for a small set of instruction overrides and explicit topics missing from the fictional handbook. The first BM25 result must match at least a quarter of the processed query terms. Short questions can pass that threshold on a single generic word.

The [index](../sanad/retrieval.py) keeps the original Arabic and English text. The baseline ranks Unicode word tokens with BM25. The hybrid search normalizes Arabic diacritics, letter variants and a short list of colloquial words. For example, it maps `اللابتوب` to `جهاز` and `ضاع` to `فقدان`. It combines the ranks from Arabic-aware BM25 and character trigrams with weights of 0.7 and 0.3. A lexical match is required. The scores describe ranking, so they cannot be read as probabilities.

## Why a keyword hit can be withheld

The [hybrid checks](../sanad/details.py) apply the quarter threshold to each candidate. Word forms such as `report` and `reported` can help a passage reach it. If the first search selects nothing, the engine can retry once with [related words](../sanad/requirements.py) that occur in the index. For example, `alert` can add `report` and `phone` can add `device`. The second search needs at least two distinct matching terms. It applies the same detail checks to the original question. BM25 and the four ranking experiments use no retry.

**Lexical token coverage** counts overlap with the original processed query. Hybrid processing normalizes Arabic spelling and applies [the existing aliases](../sanad/retrieval.py#L19-L36). The percentage excludes extra word forms and retry terms. A passage can have zero original overlap if the second search found it entirely through related terms. The trace shows `inflection_match` when word forms helped and `query_expansion` for a successful retry. To reproduce its candidate ranks, pass `trace["ranking_query"]` to `engine.index.retrieve` with the same method and cutoff. Read `matched_terms` against the first selected source or, after abstention, the original leading candidate.

The checks look for the subject in the title and displayed paragraph. For specific requests they also look for the requested detail in the paragraph itself. A deadline for reporting damage cannot establish how long a review takes. A statement that a hold needs approval can omit the approving role. A disclaimer may still point to the right team. The checks split paragraphs at sentence boundaries and semicolons to keep the time, destination or approver close to the action. When a price divides two approval rules, the check compares the requested amount with the stated threshold. A manager who approves smaller purchases may have no role above that threshold. [Paired tests](../tests/test_requirements.py) add a relevant fact to the other language first, then to the displayed paragraph. Only the latter should change the result.

The handbook lists roles and has no staff directory. Ask **من يوافق على التعويض المالي للعميل؟** and the hybrid search returns the policy that requires approval from the operations manager. Ask **ما اسم مدير العمليات؟** and it withholds the passage. The [identity check](../sanad/details.py#L81-L94) declines recognized requests for a person's name even if you load a different handbook containing names. It can miss other ways of asking.

The [detail tests](../tests/test_details.py) also cover employment terms and payroll. A temporary permit says nothing about temporary employees. A salary certificate says nothing about deductions. The checks look for worker categories, payroll terms and deduction wording in the displayed text. Words in the same paragraph can refer to separate events, so a match alone cannot establish that one event triggered a deduction.

A replacement for a rejected leading result normally needs at least as many matching terms. For document lists, a complete multiword title match can put the checklist ahead of a passing reference to the process. The browser numbers selected passages in display order. The score and `rank` field retain their positions in the search that supplied each passage.

If no search clears the word threshold, the engine abstains. When a candidate clears the threshold but fails a detail check, the response can include `related_sources` with IDs, titles, versions, hashes and original ranks. The answer contains no excerpt, `citations` stays empty and the optional selector is skipped. The evaluation counts only selected passages.

For an amount tied to a location, the checks look for words absent from the handbook after a preposition. A phrase such as “for lodging on domestic trips” describes an expense and gives its own travel context. Sanad checks that context against the source without relying on capitalization. It has no map or place-name dictionary and can still confuse an expense with a destination.

These lexical rules can still mistake one deadline for another when a single sentence mentions both actions. The equipment policy also matches a question about when a new account will be ready, even though the policy only dates the equipment request. A valid paraphrase can also fail because it uses words missing from the source. For questions joined with a second question word or a question mark, the hybrid check looks for overlap with each part. It can miss compound requests or decline two questions that need separate policies.

## Verifying a passage

The [index](../sanad/retrieval.py#L145-L152) checks the source ID, version and SHA-256 digest against the loaded collection. A [malformed digest](../tests/test_citation_verification.py#L26-L33) raises `ValueError`. A valid digest for different content returns `verified: false`. The [browser](../sanad/static/app.js#L440-L452) also checks the collection fingerprint against the original query. A successful check confirms content identity only. The person reading the passage still needs to decide whether it answers the question.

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
