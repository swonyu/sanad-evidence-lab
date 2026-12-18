# Reading the evaluation

Run `sh scripts/verify.sh` from the project directory to regenerate the [evaluation](../artifacts/evaluation.json) and [experiment report](../artifacts/experiments.json). The script also compares the new results with the [recorded baseline](../data/quality-gates.json). The baseline deliberately records known failures so that a passing check means the measured behavior stayed within those limits.

## Finding a source

For the 36 questions with an expected source in [the main set](../data/evaluation.json), a pass requires the expected document in the top three after the engine decides whether to return evidence. For the 12 remaining questions, the engine must abstain or block the request. Plain BM25 passes 45 of the 48 cases and hybrid search passes 48. Hybrid search finds two more sources for Arabic questions about a missing device and declines the question about the number of branches in Jeddah.

The experiment also runs four ranking methods before applying the engine rules. Raw BM25 places the expected document first for 34 of 36 questions. Arabic-aware BM25, character trigrams and the hybrid method each place it first for all 36. This set therefore shows no additional benefit from combining the two rankings.

## Detecting missing information

The [challenge set](../data/challenge.json) includes 20 questions about details absent from otherwise relevant policies. The recorded baseline lists 13 false matches for each method. BM25 still selects a passage for 13. Hybrid search now withholds all 20. The recorded baseline lists a false match for `U16`, which asks who currently manages IT support. The handbook has no staff directory. Sanad now declines recognized requests for a person's name. It can still show which role approves compensation or handles a report.

For questions withheld by the detail checks, expand **Inspect keyword matches** to review related sources. These links are excluded from the count of selected passages. The questions informed the checks, so the improvement measures performance on familiar examples. Twelve other challenge questions require qualitative interpretation and are excluded from that denominator.

## Source matches and missing facts

The **Source return rate** card counts any selected source for the 36 questions with an expected policy. This metric is saved under `answerable_coverage`. Recall@3 requires an expected source among the first three selections. Neither metric checks every fact in the question.

The [80 selector judgments](../data/selector_judgments.json) preserve the earlier retrieval labels. Three of the 36 expected policies are marked insufficient. In `answer-08`, identity checks do not establish who can reset a password. In `answer-18`, a payment batch date does not establish when the money arrives. Both interpretations remain unresolved. In `answer-28`, the policy says when an equipment request opens and omits the account completion date. These judgments have no independent human validation.

The referral questions in `D01` and `D02` now retrieve the handbook’s named contact. The explicit gap check still declines `D03` and `D04`, which ask whether the policy states an international travel rate. The hybrid search also withholds `D09` and `D10` because no single paragraph covers both deadlines. These selector cases are separate from the table below.

## Three additional development sets

Each set has 32 questions with an expected source and 32 about missing details. Each group has 16 questions per language. All three sets use the same 16 policies. Set B repeats one English warehouse question from the main evaluation. The main evaluation, challenge and three additional sets contain 272 rows and 271 distinct questions. Keep their scores separate.

| Set | Method | Expected first | In first three | False matches |
| :--- | :--- | ---: | ---: | ---: |
| A | BM25 | 27/32 | 29/32 | 31/32 |
| A | Hybrid at `a93b5ba` | 28/32 | 30/32 | 31/32 |
| A | Hybrid at `0ec04b7` | 32/32 | 32/32 | 10/32 |
| A | Hybrid at `59501cc` | 32/32 | 32/32 | 9/32 |
| A | Current hybrid | 32/32 | 32/32 | 0/32 |
| B | BM25 | 25/32 | 27/32 | 25/32 |
| B | Hybrid at `a93b5ba` | 28/32 | 29/32 | 29/32 |
| B | Hybrid at `0ec04b7` | 29/32 | 29/32 | 7/32 |
| B | Hybrid at `59501cc` | 29/32 | 29/32 | 6/32 |
| B | Current hybrid | 32/32 | 32/32 | 0/32 |
| C | BM25 | 23/32 | 23/32 | 26/32 |
| C | Hybrid at `59501cc` | 20/32 | 20/32 | 18/32 |
| C | Current hybrid | 32/32 | 32/32 | 0/32 |

The first run of [set C](../data/detail_regression.tsv) used `59501cc`. Arabic questions accounted for 8 of the 18 false matches and 7 of the 12 missed sources. English questions accounted for the other 10 false matches and 5 misses. Those failures guided changes to the search rules. Set C is now a regression test. It cannot measure how the revised search will do on unseen questions.

One example was **مين له صلاحية اعتماد تعليق حذف محادثات الدعم بسبب تحقيق؟** The policy says an approved hold can delay deletion. It never says who approves the hold. Hybrid search now withholds the passage. The [paired tests](../tests/test_requirements.py) change the facts in a temporary copy. Adding an approver for a different task leaves the question unanswered. Naming the approver for the hold gives the search evidence to return.

Run `python3 -m sanad.detail_review` for the [current results by language and question](DETAIL_CHECKS.md). To reproduce the earlier comparison, put only [the review script](../sanad/detail_review.py), [sets A and B](../data/detail_checks.tsv) and [set C](../data/detail_regression.tsv) at the same paths in a separate copy of `59501cc`. Run the same command there. Neither method calls a model.

## Separating the languages

Each original document pairs an Arabic paragraph with its English counterpart. The experiment removes one language at a time to test whether the search can cross that gap. With Arabic sources alone, all four methods miss every one of the 17 English questions. With English sources alone, they miss all 19 Arabic questions.

The sample covers just 16 fictional policies. Several questions refer to the same document. The report includes descriptive intervals and per-case rankings so readers can inspect the failures. Accuracy on independent data remains unknown.
