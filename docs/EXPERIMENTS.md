# Reading the evaluation

Run `sh scripts/verify.sh` from the project directory to verify the saved [evaluation](../artifacts/evaluation.json) and [experiment report](../artifacts/experiments.json) before testing. The script compares a fresh run with the [recorded baseline](../data/quality-gates.json) without replacing either file. The baseline includes known failures, so a pass means the results stayed within those limits.

After an intentional change to the search rules, run `python3 -m sanad.evaluate` and `python3 -m sanad.experiments --check` to refresh both files. Review the changed results and run verification again.

## Finding a source

For the 36 questions with an expected source in [the main set](../data/evaluation.json), a pass requires the expected document in the top three after the engine decides whether to return evidence. For the 12 remaining questions, the engine must abstain or block the request. Plain BM25 passes 45 of the 48 cases and hybrid search passes 48. Hybrid search finds two more sources for Arabic questions about a missing device and declines the question about the number of branches in Jeddah.

The experiment also runs four ranking methods before title preference or detail checks. The fusion control uses `title_aware=False`, as does the fixed candidate condition in the selector review. Raw BM25 places the expected document first for 34 of 36 questions. Arabic-aware BM25, character trigrams and the hybrid method each place it first for all 36. This set therefore shows no additional benefit from combining the two rankings.

## Detecting missing information

The [challenge set](../data/challenge.json) includes 20 questions about details absent from otherwise relevant policies. The recorded baseline lists 13 false matches for each method. BM25 still selects a passage for 13. Hybrid search now withholds all 20. The recorded baseline lists a false match for `U16`, which asks who currently manages IT support. The handbook has no staff directory. Sanad now declines recognized requests for a person's name. It can still show which role approves compensation or handles a report.

For questions withheld by the detail checks, expand **Inspect keyword matches** to review related sources. These links are excluded from the count of selected passages. The questions informed the checks, so the improvement measures performance on familiar examples. Twelve other challenge questions require qualitative interpretation and are excluded from that denominator.

## Source matches and missing facts

The **Source return rate** card counts any selected source for the 36 questions with an expected policy. This metric is saved under `answerable_coverage`. Recall@3 requires an expected source among the first three selections. Neither metric checks every fact in the question.

The [80 selector judgments](../data/selector_judgments.json) preserve the earlier retrieval labels. Three of the 36 expected policies are marked insufficient. In `answer-08`, identity checks do not establish who can reset a password. In `answer-18`, a payment batch date does not establish when the money arrives. Both interpretations remain unresolved. In `answer-28`, the policy says when an equipment request opens and omits the account completion date. These judgments have no independent human validation.

Try **متى يجهز حساب الموظف الجديد؟** or **When will the new joiner account be ready?** in Ask. Both methods keep the original source match for `answer-28`. The timing warning explains that the first passage gives no clear date for the account. If the optional selector chooses a passage that still lacks a clear time, Sanad rejects that choice and keeps the original source and warning. The [tests](../tests/test_policy_transfer.py) add a date to the opposite language first. Only a date in the displayed excerpt clears the warning.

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

## One candidate per search

[Set D](../data/detail_depth.tsv) adds 32 development questions, split equally by language and by whether a source should be returned. Across sets A through D, the unmodified fusion ranking places the expected policy first for 105 of 112 source questions. Checking the full title before the cutoff raises this to 110. Six questions use a successful retry. Two need a different leading policy. The other four retrieve the right policy initially but need extra words to clear the evidence checks. With one candidate per search, all 112 missing details result in abstention. These questions helped shape the method.

Run `python3 -m sanad.detail_review` for the [current results by language and question](DETAIL_CHECKS.md). The original ranking comparison uses the question as written. The final selection counts include the evidence checks and a possible retry. No model is used. Earlier versions predate the title preference and require their own review script.

## Questions with background information

[Set E](../data/detail_context.tsv) pairs a source question and a missing detail in each language for every policy. The first run with one candidate per search scored **42/64**. It selected the expected policy alone for 21 of 32 source questions and correctly withheld evidence for 21 of 32 missing details. The questions and their labels were withheld during the preceding ranking change.

Those 22 errors guided changes to how the search handles background, timing and requested facts. The current [regression tests](../tests/test_requirements.py) require the single expected policy and its original paragraph, or an abstention with no citations. The 64 cases now pass at cutoffs of one, three and five. This measures a fix on known questions.

Two extra questions exposed false matches on prices. One asked about an annual limit on paid course fees. The other asked about the cost of a warehouse visitor badge. The revised checks withhold both. Neither question counts toward set E.

## Exact citations at different cutoffs

[Set F](../data/detail_followup.tsv) was first scored after the set E changes. A pass on a question with an expected source requires that source alone. A correct policy alongside an unrelated citation fails this check even when it would count as a source hit in the main evaluation.

| First run on set F | Expected policy alone | Correct abstention | Total |
| :--- | ---: | ---: | ---: |
| One candidate | 24/32 | 23/32 | 47/64 |
| Three candidates | 22/32 | 23/32 | 45/64 |
| Five candidates | 22/32 | 23/32 | 45/64 |

The two additional failures involved active sign-ins after losing a device and signing for equipment. The search now checks for session and equipment evidence in every candidate. A broad request like **access** can still return both the remote access and vendor access policies. Set F now passes at all three cutoffs. These questions helped shape the changes and are part of the regression suite.

## One question per policy in each language

[Set G](../data/detail_transfer.tsv) was written separately and scored after the changes for set F. Each language has eight questions with a source and eight asking about missing details. Each of the 16 policies has one question in Arabic and one in English.

| First run on set G | Expected policy alone | Correct abstention | Total |
| :--- | ---: | ---: | ---: |
| One candidate | 14/16 | 10/16 | 24/32 |
| Three candidates | 13/16 | 10/16 | 23/32 |
| Five candidates | 13/16 | 10/16 | 23/32 |

With one candidate, the search missed the compensation approval and domestic hotel questions. It returned evidence for six missing details, including a shipment inspection time and accepted file formats for receipts. With three or five candidates, a question about opening the document store on a personal laptop also returned the new hire policy. That extra citation counted as a failure.

The [regression tests](../tests/test_requirements.py) now pass all 32 cases at each cutoff. They also change the underlying policy. Giving a date for laptop collection should leave a question about the collection point unanswered. Adding a pickup office to the displayed paragraph should allow the citation. These tests cover known wording and policy edits.

The main evaluation, challenge and sets A through G contain 464 rows and 463 distinct questions. The first-run scores above record earlier versions. Running the current code reproduces the [current tables](DETAIL_CHECKS.md). The small synthetic samples and repeated policy topics limit what can be inferred about other handbooks.

## Sixteen policy scenarios

The [scenario file](../data/detail_scenarios.tsv) adds eight Arabic and eight English questions. Each language has four with an expected source and four about missing details. The wording includes close paraphrases of familiar questions, with no exact repeats. These cases are separate from the 384 questions in sets A through G and the totals above.

At `15890aa`, hybrid search passed **12/16** with one candidate per search and **11/16** with three or five. At every cutoff it missed two Arabic questions, one about approval for a missing receipt and one about written quotes for a SAR 3,200 purchase. It also cited the hotel limit for a mileage rate and the complaint policy for a final resolution deadline. At three or five candidates it added a third false match, citing the supplier checklist for an email address it never gives.

Run the [scenario test](../tests/test_scenarios.py) from the project root with generation off.

```sh
python3 -m unittest discover -s tests -p 'test_scenarios.py'
```

For each question, the test checks all three cutoffs. A supported request must return only the expected policy and quote its original paragraph in the question’s language. A missing detail must produce an abstention with no citations. After the changes, all 16 passed at each cutoff. These questions guided the changes and now serve as regression tests. Performance on new policies remains unknown.

## Separating the languages

Each original document pairs an Arabic paragraph with its English counterpart. The experiment removes one language at a time to test whether the search can cross that gap. With Arabic sources alone, all four methods miss every one of the 17 English questions. With English sources alone, they miss all 19 Arabic questions.

The sample covers just 16 fictional policies. Several questions refer to the same document. The report includes descriptive intervals and per-case rankings so readers can inspect the failures. Accuracy on independent data remains unknown.

## Two new policy collections

The [museum](../data/museum/corpus.json) and [radio station](../data/radio/corpus.json) each have eight fictional policies. Each language has one question per policy and eight questions about missing information. The [museum questions](../data/museum/questions.tsv) and [radio questions](../data/radio/questions.tsv) include the reason for each label.

The first run used `4319e86` before these questions informed the checks. Hybrid search returned a source for 20 of the 32 missing details at every cutoff. For example, the museum sets a 40-minute session length for the photography bench. It gives no daily booking limit. With three or five candidates, four more answers included an unrelated source alongside the right one.

| Run | Candidates per search | Expected source alone | Correct abstentions | Total |
| :--- | ---: | ---: | ---: | ---: |
| First | 1 | 28/32 | 12/32 | 40/64 |
| First | 3 or 5 | 24/32 | 12/32 | 36/64 |
| After reviewing the misses | 1, 3 or 5 | 32/32 | 32/32 | 64/64 |

Run the [transfer tests](../tests/test_policy_transfer.py) from the project directory.

```sh
python3 -m unittest discover -s tests -p 'test_policy_transfer.py'
```

The tests check the original files by hash, run each cutoff separately and compare the full excerpt with the source in the question’s language. They also remove facts from other fictional policies while keeping the same questions. Adding or removing a fact should change the result even if the other language still contains it.

Additional development checks cover instructions without a named actor, measurements along different axes and collection times that differ from notification times. For example, a direction to delete records after 30 days leaves open who deletes them. Those paired tests are separate from the 64 questions in the table.

These are development results. The same questions guided the changes. Matching a source does not prove that every detail is supported, and the counts do not estimate performance on unseen policies. The original handbook evaluation and ranking controls remain separate.

## Can I renew the loan?

The [observatory handbook](../data/observatory/book.json) says a visitor can borrow two star charts and return them to a blue tray. Ask **كم خريطة نجوم أقدر أستعير في المرة الواحدة؟** and the Arabic word **خريطتين** gives the limit. Ask **هل أقدر أجدد استعارة خريطة النجوم؟** and the same paragraph leaves the question open. Citing it for a renewal would be misleading.

The next test used [16 new questions](../data/observatory/cases.json) after the museum and radio changes. The questions and answers were fixed before the first run. Each score requires the expected source alone or no citation when a detail is missing. The same cases run separately with one, three and five candidates per search.

| Hybrid version | Expected source only | Correctly withheld | Total at each cutoff |
| - | - | - | - |
| First run on `3044d4b` | 4/8 | 6/8 | 10/16 |
| After the fixes | 8/8 | 8/8 | 16/16 |

The other missed details were a return location, a print size and the interval for recording meteor counts. Instructions to log the counts also produced a citation for a question about who collects the log. The handbook never names a collector.

Run the [policy tests](../tests/test_observatory.py) from the project root. They also change facts in temporary copies and check how the result changes. The 16 cases now guide development. Testing another handbook would give a new first-run result.

```sh
python3 -m unittest discover -s tests -p 'test_observatory.py'
```

## What color is the ribbon?

The [theatre handbook](../data/theatre/book.json) tells the crew to tie a purple ribbon to a hat box when two characters share it. Ask **What color ribbon do I use?** in that situation and the answer is in the text. Ask **How wide should the ribbon on a hat box be?** and the same paragraph gives no width. On the first run, Sanad cited it for the width and missed the color.

Another pair starts with **من أي رقم نبدأ ترقيم حوامل الشعر المستعار؟** The policy gives the range 11 to 18. It says nothing about how tall to make the numbers. Sanad initially missed the starting number and supplied a citation for the height.

The six policies and [24 expected results](../data/theatre/cases.json) were fixed before the first run. Twelve questions have one answer and twelve call for no citation. A match requires the exact source list. The tests also check the language of the excerpt and verify the source against the text. Generation stays off.

| Hybrid search | Correct source | Correctly withheld | Arabic | English | Total |
| - | - | - | - | - | - |
| First run at [eceefb3](https://github.com/swonyu/sanad-evidence-lab/commit/eceefb31942322b5e994d8899fba53bd5662a058) | 10/12 | 8/12 | 10/12 | 8/12 | 18/24 |
| After the fixes | 12/12 | 12/12 | 12/12 | 12/12 | 24/24 |

Each row held at one, three and five candidates per search. The same 24 questions ran three times. The second row measures regression coverage because the failures guided the changes. A new handbook can still use wording the rules miss.

Run this from the project root. The [tests](../tests/test_theatre.py) also change facts in a workshop policy to check whether the answer changes with the evidence.

```sh
python3 -m unittest discover -s tests -p 'test_theatre.py'
```
