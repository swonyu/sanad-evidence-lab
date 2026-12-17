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
| False matches on missing details | 13/20 | 1/20 |

The remaining false match asks for the current IT support manager. The handbook gives no name. On [two additional sets](docs/DETAIL_CHECKS.md), hybrid search returned a passage for **10 of 32** and **7 of 32** missing details. It found the expected source for **32 of 32** and **29 of 32** source questions. All sets informed development. The [experiment notes](docs/EXPERIMENTS.md) show the individual errors and explain why these scores cannot establish accuracy on new data.

## Reproduce the checks

Run the [comparison tests](tests/test_compare.py) from the project directory with Python alone.

```sh
python3 -m unittest discover -s tests -p 'test_compare.py'
```

For **وش اسوي لو اللابتوب ضاع؟**, BM25 abstains and hybrid search cites `SEC-01`. Ask for the current Bitcoin price and both abstain. [`EvidenceEngine.compare`](sanad/engine.py) runs both searches without calling a model.

On macOS or Linux, run the unit tests, regenerate the synthetic reports and compare the results with the recorded baseline.

```sh
sh scripts/verify.sh
python3 -m sanad.detail_review
```

For the optional [browser suite](scripts/browser_review.mjs#L14-L51), use Node.js, Playwright and an installed Chromium browser. Run it after the core checks. Set `SANAD_PLAYWRIGHT_MODULE` to the Playwright package directory if it lives outside the project. Set `SANAD_BROWSER_EXECUTABLE` if Chromium is outside Playwright's default location.

```sh
node scripts/browser_review.mjs
```

The suite starts its own loopback server and writes `artifacts/ui-v04-qa.json`. [FU02](tests/browser/fine_contracts.mjs#L309-L350) reads Chromium's accessibility tree through the [DevTools Protocol](tests/browser/fine_contracts.mjs#L56-L69). Other engines cannot pass that check. The [print test](tests/browser/fine_contracts.mjs#L502-L534) also checks text in the generated PDF when `pdftotext` is installed.

## Optional local model

The interface checks for a local Ollama service. The default search returns excerpts without running a model. If a compatible model is already available, **Use local model to select evidence** lets it choose a source or decline the question. The app displays the original paragraph. It never downloads model weights.

See [how retrieval and citation checks work](docs/ARCHITECTURE.md). The original code and synthetic fixtures are available under the [MIT license](LICENSE).
