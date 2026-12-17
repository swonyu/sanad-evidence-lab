# Reading the evaluation

Run `sh scripts/verify.sh` from the project directory to regenerate the [evaluation](../artifacts/evaluation.json) and [experiment report](../artifacts/experiments.json). The script also compares the new results with the [recorded baseline](../data/quality-gates.json). The baseline deliberately records known failures so that a passing check means the measured behavior stayed within those limits.

## Finding a source

For the 36 supported questions in [the main set](../data/evaluation.json), a pass requires the expected document in the top three after the engine decides whether to return evidence. For the 12 remaining questions, the engine must abstain or block the request. Plain BM25 passes 45 of the 48 cases and the hybrid method passes 47. The two extra matches are an Arabic question with diacritics and a colloquial question about a missing laptop.

The experiment also runs four ranking methods before applying the engine rules. Raw BM25 places the expected document first for 34 of 36 questions. Arabic-aware BM25, character trigrams and the hybrid method each place it first for all 36. This set therefore shows no additional benefit from combining the two rankings.

## Detecting missing information

The [challenge set](../data/challenge.json) includes 20 questions about details absent from otherwise relevant policies. Each method returned a passage on 13 of those questions. The missed cases differ. Question `U08` drew a passage only from the baseline, while `U15` drew one only from the hybrid method. Twelve other challenge questions require qualitative interpretation and are excluded from that denominator.

The separate [80 development cases](../data/selector_judgments.json) record which specific facts a passage would need to cover. These judgments support local selector tests and preserve the earlier source labels. They were written for the same fictional material and have no independent human validation.

## Separating the languages

Each original document pairs an Arabic paragraph with its English counterpart. The experiment removes one language at a time to test whether the search can cross that gap. With Arabic sources alone, all four methods miss every one of the 17 English questions. With English sources alone, they miss all 19 Arabic questions.

The sample covers just 16 fictional policies. Several questions refer to the same document. The report includes descriptive intervals and per-case rankings so readers can inspect the failures. Accuracy on independent data remains unknown.
