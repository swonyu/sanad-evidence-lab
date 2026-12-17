# Sanad · سند

Sanad searches a fictional company handbook in Arabic and English. Ask a question, compare two search methods and check which passage each one found. The local demo runs on Python 3.11 or newer with the standard library alone.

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
4. Try **كم عدد فروع الشركة في جدة؟** Both methods return a supplier policy, even though the handbook gives no branch count. A matching citation can still be irrelevant.

[See the full Arabic example and citation check](docs/workbench.png) or inspect the [16 fictional policies](data/corpus.json).

## What the evaluation measures

The [saved evaluation](artifacts/evaluation.json) contains 36 questions with a known source and 12 where the system should decline to answer. The baseline retrieved the expected source among its first three results for 34 of 36 questions. The hybrid method retrieved it for all 36. Both correctly withheld an answer in 11 of the 12 remaining cases.

The harder test asks about a familiar topic while withholding a specific detail. Both methods still returned a passage for **13 of 20** such questions. The [experiment notes](docs/EXPERIMENTS.md) explain why these small, authored examples cannot establish accuracy on new data.

## Reproduce the checks

Run the [comparison tests](tests/test_compare.py#L13-L34) from the project directory with Python alone.

```sh
python3 -m unittest discover -s tests -p 'test_compare.py'
```

For **وش اسوي لو اللابتوب ضاع؟**, BM25 abstains and hybrid search cites `SEC-01`. Ask for the current Bitcoin price and both abstain. [`EvidenceEngine.compare`](sanad/engine.py#L215-L221) runs both searches without calling a model.

On macOS or Linux, run the unit tests, regenerate the synthetic reports and compare the results with the recorded baseline.

```sh
sh scripts/verify.sh
```

The optional browser suite needs Node.js, Playwright, an installed Chromium browser and `pdftotext`. Run it after the core checks. If Playwright lives outside the project, set `SANAD_PLAYWRIGHT_MODULE` to its package directory.

```sh
node scripts/browser_review.mjs
```

## Optional local model

The interface checks for a local Ollama service. The default search returns excerpts without running a model. If a compatible model is already available, **Use local model to select evidence** lets it choose a source or decline the question. The app displays the original paragraph. It never downloads model weights.

See [how retrieval and citation checks work](docs/ARCHITECTURE.md). The original code and synthetic fixtures are available under the [MIT license](LICENSE).
