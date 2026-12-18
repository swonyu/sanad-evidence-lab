# Sanad · سند

Sanad searches a fictional company handbook in Arabic and English. Ask a question, compare two search methods and check which passage each one found. The local demo runs on Python 3.11 or newer with the standard library alone.

[Run two Arabic questions in Python](docs/ARCHITECTURE.md#one-policy-two-questions) without a browser, server or model. For the lost laptop question, hybrid search finds `SEC-01` and plain BM25 misses it. Ask about a fine and BM25 incorrectly cites `SEC-01`. Hybrid search withholds the citation because the policy gives a reporting deadline and says nothing about a fine.

[![Sanad running locally with Ask, Evaluation and Sources tabs](docs/sanad.png)](docs/workbench.png)

## Try it locally

From the project directory, run

```sh
python3 -m sanad.server
```

Open [the workbench](http://127.0.0.1:8767) on the same computer. On macOS, you can also open `run.command`. Press Ctrl+C in the terminal to stop the server. Keep the server on loopback.

1. Select **Find evidence** for the prefilled question **كم مدة الإبلاغ عن فقدان الجهاز؟**
2. Check the passage from `SEC-01`. The fictional policy gives employees 60 minutes to report a lost device. Select **Verify source** to compare its ID, version and content hash with the loaded handbook.
3. Try **وش اسوي لو اللابتوب ضاع؟** and select **Compare methods**. The Arabic spelling and vocabulary rules let the hybrid search find the device policy where plain BM25 misses it.
4. Select **Compare methods** for **كم عدد فروع الشركة في جدة؟** BM25 returns a supplier policy. Hybrid search declines because the passage gives no branch count. Expand the keyword matches to see which document shared words with the question.

[See the full Arabic example and citation check](docs/workbench.png) or inspect the [16 fictional policies](data/corpus.json).

## What the evaluation measures

The [main evaluation](artifacts/evaluation.json) checks whether an expected policy appears among the first three selected passages. The **Source return rate** card measures how often these same 36 questions returned any passage. A policy can match the topic and still leave the question unanswered. For example, the onboarding policy says who prepares an account but gives no completion time.

| Synthetic development cases | BM25 | Hybrid |
| :--- | ---: | ---: |
| Expected source found | 34/36 | 36/36 |
| Correctly withheld or blocked | 11/12 | 12/12 |
| False matches on missing details | 13/20 | 0/20 |

A harder [set of 64 questions](data/detail_regression.tsv) exposed a problem the first 20 checks missed. Hybrid search found the right policy for 20 of 32 source questions and cited a policy for 18 of 32 questions the handbook could not answer. For example, remote access expires after 30 days. That tells you how long access lasts. It leaves out how early you need to apply for renewal.

After the fix, the expected policy comes first for all 32 source questions and hybrid search withholds all 32 missing details in that set. The same counts hold separately for [two earlier sets](docs/DETAIL_CHECKS.md). These sets helped shape the rules. The [experiment notes](docs/EXPERIMENTS.md) give the earlier scores and explain why passing these checks tells us little about accuracy on new questions.

A [fourth development set](data/detail_depth.tsv) helped expose a cutoff problem. With only one candidate, **وش شروط الوصول عن بعد؟** used to retrieve the vendor data policy. Both policies mention access. The full Arabic heading includes **عن بعد**, two words omitted from keyword scoring. Matching the heading before the cutoff now puts the remote access policy first. [The results](docs/DETAIL_CHECKS.md) separate this ranking change from the later evidence checks.

The next [64 questions](data/detail_context.tsv) put the request in context. With one candidate per search, the first run passed 42 of 64. For example, the search treated a warehouse mentioned in a new hire’s background as a required subject of the equipment policy. It also mistook a complaint acknowledgment deadline for a deadline to resolve the complaint. The revised checks pass the 64 questions that guided those changes.

The [following set](data/detail_followup.tsv) first scored 47/64 with one candidate and 45/64 with three or five. Two answers included an unrelated citation alongside the right one. For example, a question about signing for equipment also returned the supplier invoice policy. [The experiment notes](docs/EXPERIMENTS.md#questions-with-background-information) separate those first attempts from the results after tuning.

The [32 questions in set G](data/detail_transfer.tsv) scored 24/32 on the first run with one candidate and 23/32 with three or five. A reporting deadline was enough for the search to cite a policy when asked how long a shipment inspection takes. It now checks for a time tied to the inspection. [Set G](docs/EXPERIMENTS.md#one-question-per-policy-in-each-language) is part of the regression suite.

The [museum and radio questions](docs/EXPERIMENTS.md#two-new-policy-collections) test what happens when the handbook changes. With three candidates, hybrid search first passed 36 of 64 questions. In one case it cited a 40-minute session length as evidence for a daily booking limit. After reviewing the misses, the same 64 questions pass at all three cutoffs. They now serve as regression tests.

**هل أقدر أجدد استعارة خريطة النجوم؟** The [observatory](docs/EXPERIMENTS.md#can-i-renew-the-loan) lets each visitor borrow two charts. It says nothing about renewals. The first run cited that policy anyway. Hybrid search passed 10 of 16 new questions on that run. After the fixes all 16 passed. [Change the policy facts](tests/test_observatory.py) to see which answers should change.

A theatre policy gives the ribbon color but leaves out its width. Sanad initially got both questions wrong. The [theatre test](docs/EXPERIMENTS.md#what-color-is-the-ribbon) shows the first 18/24 result and the 24/24 replay after the fix.

## Reproduce the checks

Run the [comparison tests](tests/test_compare.py) from the project directory with Python alone.

```sh
python3 -m unittest discover -s tests -p 'test_compare.py'
```

For **وش اسوي لو اللابتوب ضاع؟**, BM25 abstains and hybrid search cites `SEC-01`. Ask for the current Bitcoin price and both abstain. [`EvidenceEngine.compare`](sanad/engine.py) runs both searches without calling a model.

On macOS or Linux, check the saved reports, run the unit tests and compare a fresh run with the recorded baseline. Verification leaves both reports in place. [Refresh the reports](docs/EXPERIMENTS.md#reading-the-evaluation) after changing the search rules.

```sh
sh scripts/verify.sh
python3 -m sanad.detail_review
```

The [Verify workflow](.github/workflows/verify.yml) runs the same checks on pushes and pull requests to `main`. It compares the generated tables with [the published results](docs/DETAIL_CHECKS.md). The tests use local mock services and need no model or credentials.

The [detail tests](tests/test_details.py) distinguish a role from a person’s name and a price from a phone number. The [regression tests for sets A through G](tests/test_requirements.py) check each of the 384 questions with one, three and five candidates per search. They also change one policy at a time. A deadline for paying a bill should leave a shipment review question unanswered. Add a review deadline to the displayed paragraph and the same question should return the passage.

```sh
python3 -m unittest discover -s tests -p 'test_requirements.py'
```

**When must a complaint be resolved?** The sample policy gives two business hours to acknowledge it and one business day to send an update. Neither tells you when the issue must be resolved. The [separate 16-question check](docs/EXPERIMENTS.md#sixteen-policy-scenarios) expects hybrid search to withhold the citation.

```sh
python3 -m unittest discover -s tests -p 'test_scenarios.py'
```

## Optional browser checks

Run the [browser suite](scripts/browser_review.mjs#L15-L54) after the core checks. It uses Node.js, Playwright and an installed browser. Set `SANAD_PLAYWRIGHT_MODULE` to the Playwright package directory if it lives outside the project. Set `SANAD_BROWSER_EXECUTABLE` only when you need to point a run at a specific executable for that engine.

The suite starts its own loopback server. Chromium is the default and writes `artifacts/ui-v04-qa.json`. Run each installed engine separately to keep the reports side by side.

```sh
node scripts/browser_review.mjs
SANAD_BROWSER_ENGINE=webkit node scripts/browser_review.mjs --output artifacts/ui-v04-webkit.json
SANAD_BROWSER_ENGINE=firefox node scripts/browser_review.mjs --output artifacts/ui-v04-firefox.json
```

All three engines run [FU07](tests/browser/fine_contracts.mjs#L696-L845). Playwright follows keyboard focus, finds controls by role and name, and checks values such as the Arabic text in the question field. These checks do not exercise a screen reader or native input.

Chromium also runs [FU02](tests/browser/fine_contracts.mjs#L328-L416), which reads its accessibility tree through the [DevTools Protocol](tests/browser/fine_contracts.mjs#L56-L69). WebKit and Firefox report FU02 as [unsupported](tests/browser/fine_contracts.mjs#L72-L78). On those engines, `all_passed` stays false even when every applicable check passes. The [exit status](scripts/browser_review.mjs#L228-L237) follows `all_applicable_passed`.

In **Ask**, enter **وش اسوي لو اللابتوب ضاع؟** and choose **Find evidence**. Print the result. Look for the submitted question, the 60-minute deadline, the password warning and `SEC-01`. An unsent edit stays in the browser.

The [print test](tests/browser/fine_contracts.mjs#L488-L574) checks Ask, Evaluation and Sources in all three engines. Chromium also saves A4 and Letter PDFs in memory. With `pdftotext` installed, the test checks that this example fits on one page and that **خلال**, **البلاغ**, **لا تشارك** and **اللابتوب** survive extraction. Font availability and the PDF reader can affect search.

## Optional local model

The interface checks for a local Ollama service. The default search returns excerpts without running a model. If a compatible model is already available, **Use local model to select evidence** lets it choose a source or decline the question. The app displays the original paragraph. It never downloads model weights.

See [how retrieval and citation checks work](docs/ARCHITECTURE.md). The original code and synthetic fixtures are available under the [MIT license](LICENSE).
