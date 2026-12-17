# Reading the evaluation

Run `sh scripts/verify.sh` from the project directory to regenerate the [evaluation](../artifacts/evaluation.json) and [experiment report](../artifacts/experiments.json). The script also compares the new results with the [recorded baseline](../data/quality-gates.json). The baseline deliberately records known failures so that a passing check means the measured behavior stayed within those limits.

## Finding a source

For the 36 questions with an expected source in [the main set](../data/evaluation.json), a pass requires the expected document in the top three after the engine decides whether to return evidence. For the 12 remaining questions, the engine must abstain or block the request. Plain BM25 passes 45 of the 48 cases and hybrid search passes 48. Hybrid search finds two more sources for Arabic questions about a missing device and declines the question about the number of branches in Jeddah.

The experiment also runs four ranking methods before applying the engine rules. Raw BM25 places the expected document first for 34 of 36 questions. Arabic-aware BM25, character trigrams and the hybrid method each place it first for all 36. This set therefore shows no additional benefit from combining the two rankings.

## Detecting missing information

The [challenge set](../data/challenge.json) includes 20 questions about details absent from otherwise relevant policies. The recorded baseline lists 13 false matches for each method. BM25 still selects a passage for 13. Hybrid search now withholds all 20. The previous version selected a support records policy for `U16`, which asks who currently manages IT support. The handbook has no staff directory. Sanad now declines recognized requests for a person's name. It can still show which role approves compensation or handles a report.

For questions withheld by the detail checks, expand **Inspect keyword matches** to review related sources. These links are excluded from the count of selected passages. The questions informed the checks, so the improvement measures performance on familiar examples. Twelve other challenge questions require qualitative interpretation and are excluded from that denominator.

## Source matches and missing facts

The **Source return rate** card counts any selected source for the 36 questions with an expected policy. This metric is saved under `answerable_coverage`. Recall@3 requires an expected source among the first three selections. Neither metric checks every fact in the question.

The [80 selector judgments](../data/selector_judgments.json) preserve the earlier retrieval labels. Three of the 36 expected policies are marked insufficient. In `answer-08`, identity checks do not establish who can reset a password. In `answer-18`, a payment batch date does not establish when the money arrives. Both interpretations remain unresolved. In `answer-28`, the policy says when an equipment request opens and omits the account completion date. These judgments have no independent human validation.

The referral questions in `D01` and `D02` now retrieve the handbook’s named contact. The explicit gap check still declines `D03` and `D04`, which ask whether the policy states an international travel rate. The hybrid search also withholds `D09` and `D10` because no single paragraph covers both deadlines. These selector cases are separate from the table below.

## Two additional development sets

[Set A and set B](DETAIL_CHECKS.md) each have 32 questions with an expected source and 32 about missing details. They use the same fictional policies, with 16 questions per language in each group. Set B repeats one English warehouse question from the main evaluation. These examples were inspected while developing the rules. The counts stay separate because the sets overlap and have different wording.

| Set | Method | Expected first | In first three | False matches |
| :--- | :--- | ---: | ---: | ---: |
| A | BM25 | 27/32 | 29/32 | 31/32 |
| A | Earlier hybrid | 28/32 | 30/32 | 31/32 |
| A | Hybrid at `0ec04b7` | 32/32 | 32/32 | 10/32 |
| A | Current hybrid | 32/32 | 32/32 | 9/32 |
| B | BM25 | 25/32 | 27/32 | 25/32 |
| B | Earlier hybrid | 28/32 | 29/32 | 29/32 |
| B | Hybrid at `0ec04b7` | 29/32 | 29/32 | 7/32 |
| B | Current hybrid | 29/32 | 29/32 | 6/32 |

Since `0ec04b7`, one false match in each set changed to an abstention. In set A the remote access policy says nothing about temporary employees. In set B the lost device policy gives a reporting deadline and says nothing about deductions from the employee's salary.

A false match means a passage was selected even though the requested detail was missing. For example, a question about encryption still returns a retention policy. The earlier hybrid missed two set A paraphrases about a lost phone and monthly learning time. Both now retrieve their expected policy. The three source misses in set B remain. They concern a stolen phone, domestic travel approval and supplier registration documents. See the [case table](DETAIL_CHECKS.md) for both methods, including all errors.

Run `python3 -m sanad.detail_review` to print the current comparison. To check the earlier hybrid, copy only the current [review script](../sanad/detail_review.py) and [questions](../data/detail_checks.tsv) into the same relative paths in a separate copy of commit `a93b5ba`, then run that command there. Raw BM25 and hybrid rankings are unchanged across the 208 evaluation and challenge rows, which contain 207 distinct questions.

## Separating the languages

Each original document pairs an Arabic paragraph with its English counterpart. The experiment removes one language at a time to test whether the search can cross that gap. With Arabic sources alone, all four methods miss every one of the 17 English questions. With English sources alone, they miss all 19 Arabic questions.

The sample covers just 16 fictional policies. Several questions refer to the same document. The report includes descriptive intervals and per-case rankings so readers can inspect the failures. Accuracy on independent data remains unknown.
