# How Sanad retrieves evidence

## One policy, two questions

The [fictional handbook](../data/corpus.json) gives employees 60 minutes to report a missing device. It says nothing about a fine. Run this from the [project root](../README.md#try-it-locally) with Python 3.11 or newer. [`compare`](../sanad/engine.py#L265-L271) runs both methods on the same question with generation off.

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

For **وش اسوي لو اللابتوب ضاع؟**, plain BM25 finds no matching terms. The [Arabic rules](../sanad/retrieval.py#L18-L37) turn `اللابتوب` into `جهاز` and `ضاع` into `فقدان`. Look at `lost["results"][1]["trace"]["matched_terms"]` to see all three matches.

For **كم قيمة غرامة فقدان الجهاز؟**, BM25 finds the device policy. Hybrid search finds it too, then the [charge check](../sanad/details.py#L265-L296) flags `missing_charge`. The [engine](../sanad/engine.py#L196-L207) puts `SEC-01` in `related_sources` and leaves `citations` empty. A client can still link to that policy for inspection. The [comparison tests](../tests/test_compare.py#L48-L65) check that the excerpt stays out of the answer.

The last two lines check the same citation with its original hash and then 64 zeroes. Only the first matches. If a real check fails after the handbook changes, run the question again and review the new passage before citing it.

## Following a question

The [HTTP server](../sanad/server.py) accepts a question of up to 1,000 characters and returns up to five candidate passages. The [engine](../sanad/engine.py) checks for a small set of instruction overrides and explicit topics missing from the fictional handbook. The first BM25 result must match at least a quarter of the processed query terms. Short questions can pass that threshold on a single generic word.

The [index](../sanad/retrieval.py) keeps the original Arabic and English text. The baseline ranks Unicode word tokens with BM25. The hybrid search normalizes Arabic diacritics, letter variants and a short list of colloquial words. For example, it maps `اللابتوب` to `جهاز` and `ضاع` to `فقدان`. It combines the ranks from Arabic-aware BM25 and character trigrams with weights of 0.7 and 0.3. A lexical match is required. The scores describe ranking, so they cannot be read as probabilities.

### Ranking before the cutoff

`top_k` must be an integer from one through five. It limits each retrieval, including any retry. Hybrid search first ranks positive lexical matches by their fused scores. It then gives priority to titles with at least two distinct words when every normalized title word appears in the question. The title check keeps common words such as **عن بعد** that keyword scoring drops. The words can appear apart and in any order. To qualify for priority, the title and paragraph in that language must also cover all [recognized subjects](../sanad/vocabulary.py) in the question. Each group keeps its original fusion order.

For **What must I provide for supplier onboarding?**, the invoice policy mentions onboarding as a prerequisite. It ranks first by score. The supplier onboarding policy has the complete title, so it moves ahead before the cutoff. Ask **Is supplier onboarding required before invoice approval?** and the invoice policy stays first. The onboarding policy lacks the invoice subject. A title match still has to pass the same evidence checks.

```python
from sanad.engine import EvidenceEngine

engine = EvidenceEngine()
question = "وش شروط الوصول عن بعد؟"
control = engine.index.retrieve(question, top_k=1, title_aware=False)
source = engine.query(question, top_k=1)["citations"][0]
print(control[0]["id"], source["id"], source["rank"], source["fusion_rank"])
# DATA-02 SEC-02 1 2
```

## Why a keyword hit can be withheld

The [hybrid checks](../sanad/details.py) apply the quarter threshold to each candidate. Word forms such as `report` and `reported` can help a passage reach it. If the first search selects nothing, the engine can retry once with [related words](../sanad/vocabulary.py) that occur in the index. For example, `alert` can add `report` and `phone` can add `device`. The second search needs at least two distinct matching terms. It applies the same detail checks to the original question. BM25 and the four ranking experiments use no retry.

**Lexical token coverage** counts overlap with the original processed query. Hybrid processing [normalizes Arabic spelling](../sanad/text.py) and applies [the existing aliases](../sanad/retrieval.py#L18-L37). The percentage excludes extra word forms and retry terms. A passage can have zero original overlap if the second search found it entirely through related terms. The trace shows `inflection_match` when word forms helped and `query_expansion` for a successful retry. To reproduce its candidate ranks, pass `trace["ranking_query"]` to `engine.index.retrieve` with the same method and cutoff. Read `matched_terms` against the first selected source or, after abstention, the original leading candidate.

The checks look for the subject in the title and displayed paragraph. For specific requests they also look for the requested detail in the paragraph itself. A deadline for reporting damage cannot establish how long a review takes. A statement that a hold needs approval can omit the approving role. A disclaimer may still point to the right team. The checks split paragraphs at sentence boundaries and semicolons to keep the time, destination or approver close to the action. When a price divides two approval rules, the check compares the requested amount with the stated threshold. A manager who approves smaller purchases may have no role above that threshold. [Paired tests](../tests/test_requirements.py) add a relevant fact to the other language first, then to the displayed paragraph. Only the latter should change the result.

A direct question can follow an introductory statement. In **بأباشر الأسبوع الجاي وفريق التقنية يجهز لي اللابتوب، متى أوقع على إيصال استلام المعدات؟**, the question asks when the employee signs the receipt. The earlier week describes the start date. The [context checks](../sanad/requirements.py) keep the full text for retrieval and separate the timing request where punctuation and question words mark a boundary. They can also recognize a warehouse as the location of a lost device rather than the subject of the report. An explicit warehouse access condition stays in scope.

For a question about an account recovery document, a general instruction to verify identity does not name an acceptable document. For a question about final resolution of a complaint, the acknowledgment deadline is insufficient. [Changed policy tests](../tests/test_requirements.py) give the search a distractor and add the requested fact to the opposite language. Only after adding it to the displayed paragraph should the answer change. These checks depend on specific vocabulary and common grammatical forms.

The handbook lists roles and has no staff directory. Ask **من يوافق على التعويض المالي للعميل؟** and the hybrid search returns the policy that requires approval from the operations manager. Ask **ما اسم مدير العمليات؟** and it withholds the passage. The [identity check](../sanad/details.py#L88-L101) declines recognized requests for a person's name even if you load a different handbook containing names. It can miss other ways of asking.

The [detail tests](../tests/test_details.py) also cover employment terms and payroll. A temporary permit says nothing about temporary employees. A salary certificate says nothing about deductions. The checks look for worker categories, payroll terms and deduction wording in the displayed text. Words in the same paragraph can refer to separate events, so a match alone cannot establish that one event triggered a deduction.

A replacement for a rejected leading result normally needs at least as many matching terms. The list check can still prioritize an inflected title among the retrieved candidates. The browser numbers selected passages in display order. The API field `rank` records the retrieval position before detail checks. For hybrid results, `fusion_rank` is the position before title preference and `score` is the original fused score. The browser shows that original position as **raw rank**. A promoted result can have a lower score than the next result. BM25 uses its original position and score throughout.

If no search clears the word threshold, the engine abstains. When a candidate clears the threshold but fails a detail check, the response can include `related_sources` with IDs, titles, versions, hashes and both retrieval and fusion ranks. The answer contains no excerpt, `citations` stays empty and the optional selector is skipped. The evaluation counts only selected passages.

For an amount tied to a location, the checks look for words absent from the handbook after a preposition. A phrase such as “for lodging on domestic trips” describes an expense and gives its own travel context. Sanad checks that context against the source without relying on capitalization. It can still confuse an expense with a destination. For a booking approval question, the [route check](../sanad/requirements.py) recognizes a small list of local city names in both languages. It checks both endpoints of explicit routes such as **من الدمام لأبها**. The list only covers common spellings and simple routes. It grants no reimbursement rate.

The [amount parser](../sanad/vocabulary.py) reads grouped Arabic or Latin digits and a limited set of spoken riyal amounts. It reads **بألف وخمسمية ريال** as 1,500 riyals. The approval check compares this amount with the limit in the displayed paragraph. When there is also an item count, the parser looks for the number next to the currency. For **3 printers at SAR 1,500 each**, it withholds the lower tier approval rule unless it can identify an explicit order total below the threshold. It does not calculate a total from the unit price. It can miss less familiar wording, especially when a question includes several amounts. The [threshold tests](../tests/test_requirements.py) vary the policy limit independently of the question.

The [quantity checks](../sanad/quantities.py) look for the counted item in the displayed paragraph. A limit of two entries per week cannot supply the number of words per entry. Arabic dual forms can supply a count without a digit. For example, **جلستين** means two sessions. The [timing checks](../sanad/requirements.py) separate arrival instructions from event durations. These are lexical rules. They can miss a paraphrase or attach a number to the wrong noun in a long sentence.

A recurring task needs a frequency tied to that task. A schedule for auditing invoices does not answer when to audit data access. A location for filing an incident report can differ from the destination of damaged goods. A requirement to use an approved channel does not name the channel. A receipt can be readable without being a PDF. The checks look for a recognized channel or file format alongside the relevant task or item. They can miss an unfamiliar name, overlook a negation or attach an action to the wrong object in a sentence.

These lexical rules can still mistake one deadline for another when a single sentence mentions both actions. For a question about when a new account will be ready, the equipment policy gives a deadline for requesting equipment but no account completion time. Both search methods keep the source match. When the first excerpt lacks a recognizable time tied to preparation, the API returns a localized `timing_notice` and adds `readiness_time_unclear` to the trace. Ask and Compare show the notice before the source. If the optional selector chooses a paragraph that still lacks the requested time, the engine rejects the selection and keeps the original excerpt and notice. An explicit selector abstention removes the excerpt and notice. The check looks for familiar phrases within the same sentence. It can miss an indirect answer or mistake a date for a different step. A valid paraphrase can also fail because it uses words missing from the source. For questions joined with a second question word or a question mark, the hybrid check looks for overlap with each part. It can miss compound requests or decline two questions that need separate policies.

## Verifying a passage

The [index](../sanad/retrieval.py#L170-L177) checks the source ID, version and SHA-256 digest against the loaded collection. A [malformed digest](../tests/test_citation_verification.py#L26-L33) raises `ValueError`. A valid digest for different content returns `verified: false`. The [browser](../sanad/static/app.js#L456-L468) also checks the collection fingerprint against the original query. A successful check confirms content identity only. The person reading the passage still needs to decide whether it answers the question.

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
