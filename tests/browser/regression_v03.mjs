/** Preserved v0.3 UI scopes. Reruns are regressions, never new review passes.
 * Lifted from the historical project harness, with portable inputs and unified output.
 */
import fs from "node:fs";
import assert from "node:assert/strict";
const clone = (value) => structuredClone(value);
export async function runV03Regression({ browser, base, root }) {
  const results = [];
  const context = await browser.newContext();
  const status = await (await context.request.get(base + "/api/status")).json(),
    docs = await (await context.request.get(base + "/api/documents")).json(),
    query = await (
      await context.request.post(base + "/api/query", {
        data: {
          question: "How soon must a lost device be reported?",
          algorithm: "hybrid",
          generate: false,
          top_k: 3,
        },
      })
    ).json(),
    report = JSON.parse(fs.readFileSync(root + "/artifacts/evaluation.json"));
  await context.close();
  const test = async (id, title, scope, findings, body) => {
    const entry = {
      id: "V03-" + id,
      title,
      scope,
      kind: "regression",
      historical_findings: findings,
      checks: [],
      passed: false,
    };
    let p;
    try {
      p = await browser.newPage({
        viewport: { width: 1280, height: 900 },
        reducedMotion: "reduce",
      });
      p.setDefaultTimeout(7000);
      await p.context().route("**/*", (route) =>
        route
          .request()
          .url()
          .startsWith(base + "/")
          ? route.continue()
          : route.abort(),
      );
      const errors = [];
      p.on("pageerror", (e) => errors.push(e.message));
      const ok = (name, value) => {
        assert.ok(value, name);
        entry.checks.push({ name, passed: true });
      };
      await body(p, ok);
      ok("No unhandled browser exception", errors.length === 0);
      entry.passed = true;
    } catch (e) {
      entry.failure = e.message;
    } finally {
      if (p) await p.close();
      results.push(entry);
      console.log(
        id +
          " " +
          (entry.passed ? "PASS" : "FAIL") +
          " " +
          title +
          (entry.failure ? " :: " + entry.failure : ""),
      );
    }
  };
  const ready = async (p) => {
    await p.goto(base);
    await p.waitForSelector(".connection-badge.connected");
    await p.waitForFunction(
      () => document.querySelectorAll(".source-document").length === 16,
    );
  };
  const ask = async (p) => {
    await p.locator("#ask-button").click();
    await p.waitForFunction(
      () =>
        document.querySelector("#answer-status").textContent === "SOURCE MATCH",
    );
  };
  const jobs = [
    () =>
      test(
        "U01",
        "Out-of-order status recovery",
        "Older status completion must not overwrite a newer reconnect response.",
        [
          "Reproduced older status overwriting the newer footer; added request sequencing and snapshot-aware response checks.",
        ],
        async (p, ok) => {
          let calls = 0,
            release;
          const hold = new Promise((r) => (release = r));
          await p.route("**/api/status", async (r) => {
            calls++;
            if (calls === 1)
              return r.fulfill({
                status: 503,
                json: { error: "offline fixture" },
              });
            if (calls === 2) {
              await hold;
              return r.fulfill({
                json: { ...status, version: "older-status" },
              });
            }
            return r.fulfill({ json: { ...status, version: "newer-status" } });
          });
          await p.route("**/api/documents", async (r) => {
            await new Promise((x) => setTimeout(x, 60));
            await r.fulfill({ json: docs });
          });
          await p.goto(base);
          await p.waitForFunction(
            () => document.querySelectorAll(".source-document").length === 16,
          );
          await ask(p);
          await p.waitForFunction(
            () =>
              document.querySelector("#footer-version").textContent ===
              "vnewer-status",
          );
          release();
          await p.waitForTimeout(60);
          ok(
            "Latest status survives delayed older response",
            (await p.locator("#footer-version").textContent()) ===
              "vnewer-status",
          );
          ok(
            "Recovered status clears stale error tooltip",
            (await p.locator("#connection-badge").getAttribute("title")) ===
              null,
          );
        },
      ),
    () =>
      test(
        "U02",
        "Source-loading lifecycle and malformed cache",
        "Repeated retries, filtering while loading, and malformed records must not corrupt cache or crash.",
        [
          "Reproduced two concurrent retry reads and a null-document filtering exception; added coalescing, explicit loading state and validation before cache commit.",
        ],
        async (p, ok) => {
          let calls = 0,
            release;
          const hold = new Promise((r) => (release = r));
          await p.route("**/api/documents", async (r) => {
            calls++;
            if (calls === 1)
              return r.fulfill({
                status: 503,
                json: { error: "offline fixture" },
              });
            await hold;
            return r.fulfill({ json: docs });
          });
          await p.goto(base + "/#sources");
          await p.waitForSelector("#sources-error:not([hidden])");
          await p
            .getByRole("button", { name: "Retry loading sources" })
            .evaluate((b) => {
              b.click();
              b.click();
            });
          await p.locator("#source-filter").fill("Lost");
          ok(
            "Filter does not replace loading state with an empty collection",
            (await p.locator("#sources-count").textContent()) ===
              "Loading source collection…",
          );
          release();
          await p.waitForSelector(".source-document");
          ok("Double retry adds only one read", calls === 2);
          ok(
            "Pending filter applies to loaded sources",
            (await p.locator(".source-document").count()) === 1,
          );
          await p.unroute("**/api/documents");
          await p.route("**/api/documents", (r) =>
            r.fulfill({
              json: {
                documents: [null],
                corpus_fingerprint: docs.corpus_fingerprint,
              },
            }),
          );
          await p.reload();
          await p.waitForSelector("#sources-error:not([hidden])");
          await p.locator("#source-filter").fill("anything");
          ok(
            "Invalid source array remains a recoverable error",
            (await p.locator("#sources-error").isVisible()) &&
              (await p
                .getByRole("button", { name: "Retry loading sources" })
                .isVisible()),
          );
        },
      ),
    () =>
      test(
        "U03",
        "Cross-snapshot source navigation",
        "A newer citation must not open a cached older source with the same ID.",
        [
          "Reproduced old SEC-01 opening for a new version; added exact ID/version/hash/corpus matching and refresh before opening.",
        ],
        async (p, ok) => {
          await ready(p);
          await ask(p);
          const changedDocs = clone(docs),
            changed = clone(query),
            fp = "b".repeat(64);
          const doc = changedDocs.documents.find(
            (d) => d.id === changed.citations[0].id,
          );
          doc.version = "snapshot-b";
          doc.text = "Updated fictional source for snapshot B.";
          doc.source_sha256 = "a".repeat(64);
          changedDocs.corpus_fingerprint = fp;
          Object.assign(changed.citations[0], {
            version: doc.version,
            text: doc.text,
            source_sha256: doc.source_sha256,
          });
          changed.trace.corpus_fingerprint = fp;
          await p.route("**/api/status", (r) =>
            r.fulfill({
              json: {
                ...status,
                corpus: { ...status.corpus, fingerprint: fp },
              },
            }),
          );
          await p.route("**/api/documents", (r) =>
            r.fulfill({ json: changedDocs }),
          );
          await p.route("**/api/verify-citation", (r) =>
            r.fulfill({
              json: {
                verified: false,
                source_id: doc.id,
                corpus_fingerprint: fp,
                scope: "loaded_corpus_snapshot",
              },
            }),
          );
          await p.getByRole("button", { name: /Verify source.*SEC-01/ }).first().click();
          await p.waitForSelector('.verification-feedback[data-state="mismatch"]');
          await p.locator("#answer-content .citation-open").first().click();
          await p.waitForFunction(() =>
            Boolean(document.querySelector(".source-document[open], #sources-error:not([hidden])")),
          );
          ok(
            "A changed snapshot reported by verification invalidates cached source navigation",
            (await p.locator(".source-document[open]").count()) === 0,
          );
          await p.getByRole("tab", { name: "Ask 01" }).click();
          await p.route("**/api/query", (r) => r.fulfill({ json: changed }));
          await ask(p);
          await p.locator("#answer-content .citation-open").first().click();
          await p.waitForSelector(".source-document[open]");
          ok(
            "Fresh source opens rather than cached same-ID source",
            (
              await p
                .locator(".source-document[open] .source-text")
                .textContent()
            ).includes("Updated fictional source"),
          );
          await p.getByRole("tab", { name: "Ask 01" }).click();
          const stale = clone(changed);
          stale.citations[0].source_sha256 = "c".repeat(64);
          await p.unroute("**/api/query");
          await p.route("**/api/query", (r) => r.fulfill({ json: stale }));
          await ask(p);
          await p.locator("#answer-content .citation-open").first().click();
          await p.waitForSelector("#sources-error:not([hidden])");
          ok(
            "Unresolvable source mismatch refuses to open an older record",
            (await p.locator(".source-document[open]").count()) === 0,
          );
          ok(
            "Mismatch gives rerun guidance",
            (await p.locator("#sources-error").textContent()).includes(
              "Run the question again",
            ),
          );
        },
      ),
    () =>
      test(
        "U04",
        "Evaluation validity and atomic export",
        "Impossible metrics, malformed records and mixed snapshots must not become displayed/exported measured results.",
        [
          "Reproduced 150% recall and negative latency; validate complete report before replacing the last good report.",
        ],
        async (p, ok) => {
          await ready(p);
          await p.route("**/api/evaluation", (r) =>
            r.fulfill({ json: report }),
          );
          await p.getByRole("tab", { name: "Evaluation 02" }).click();
          await p.waitForSelector(".metric-card");
          ok(
            "Coverage card names the measured event",
            (await p.locator(".metric-card h3").nth(3).textContent()) === "Source return rate",
          );
          ok(
            "Coverage description measures source matches rather than answers",
            (await p.locator(".metric-card").nth(3).textContent()).includes(
              "Questions with an expected policy that returned any source match.",
            ),
          );
          const original = await p
            .locator(".metric-card")
            .first()
            .textContent();
          const invalid = clone(report);
          invalid.results[0].metrics.recall_at_3 = 1.5;
          invalid.results[0].metrics.p50_ms = -1;
          await p.route("**/api/evaluate", (r) => r.fulfill({ json: invalid }));
          await p.locator("#run-evaluation").click();
          await p.waitForSelector("#evaluation-error:not([hidden])");
          ok(
            "Invalid rerun does not replace the valid displayed report",
            (await p.locator(".metric-card").first().textContent()) ===
              original,
          );
          const [download] = await Promise.all([
            p.waitForEvent("download"),
            p.locator("#download-evaluation").click(),
          ]);
          const exported = JSON.parse(fs.readFileSync(await download.path()));
          ok(
            "Export remains the last good report after invalid rerun",
            exported.results[0].metrics.recall_at_3 ===
              report.results[0].metrics.recall_at_3,
          );
          await p.unroute("**/api/evaluation");
          const other = clone(report);
          other.corpus_fingerprint = "f".repeat(64);
          await p.route("**/api/evaluation", (r) => r.fulfill({ json: other }));
          await p.reload();
          await p.waitForSelector("#evaluation-error:not([hidden])");
          ok(
            "Different-corpus report is not exportable",
            (await p.locator("#download-evaluation").isDisabled()) &&
              (await p.locator(".metric-card").count()) === 0,
          );
        },
      ),
    () =>
      test(
        "U05",
        "Hostile source and report text",
        "Treat markup, event handlers and script-like strings as inert data across query, source and report views.",
        [
          "No injection executed; existing textContent-based rendering was retained.",
        ],
        async (p, ok) => {
          const hostile =
            '<img src=x onerror="window.uiInjection=1"><script>window.uiInjection=2</script>';
          const q = clone(query),
            d = clone(docs),
            r = clone(report);
          q.question = hostile;
          q.answer = hostile;
          q.citations[0].title = hostile;
          q.citations[0].text = hostile;
          d.documents[0].title = hostile;
          d.documents[0].text = hostile;
          r.dataset.name = hostile;
          r.results[0].cases[0].question = hostile;
          await p.route("**/api/query", (x) => x.fulfill({ json: q }));
          await p.route("**/api/documents", (x) => x.fulfill({ json: d }));
          await p.route("**/api/evaluation", (x) => x.fulfill({ json: r }));
          await ready(p);
          await ask(p);
          ok(
            "Question and source markup is literal text",
            (await p.locator(".answer-text").textContent()) === hostile,
          );
          await p.getByRole("tab", { name: "Sources 03" }).click();
          ok(
            "Hostile source title stays text",
            (await p.locator(".source-document h2").first().textContent()) ===
              hostile,
          );
          await p.getByRole("tab", { name: "Evaluation 02" }).click();
          await p.waitForSelector(".metric-card");
          ok(
            "Report title stays text",
            (await p.locator(".report-meta h2").textContent()) === hostile,
          );
          ok(
            "No injected image, script or handler executed",
            (await p.locator("img").count()) === 0 &&
              (await p.evaluate(() => window.uiInjection === undefined)),
          );
        },
      ),
    () =>
      test(
        "U06",
        "Delayed clipboard permission failure",
        "A later clipboard rejection must not steal focus from a new editing task or hidden view.",
        [
          "Reproduced permission rejection moving focus from the question to manual-copy text; guarded fallback focus by current user focus and visibility.",
        ],
        async (p, ok) => {
          await p.addInitScript(() => {
            Object.defineProperty(navigator, "clipboard", {
              value: {
                writeText: () =>
                  new Promise(
                    (resolve, reject) => (window.rejectClipboard = reject),
                  ),
              },
            });
          });
          await ready(p);
          await ask(p);
          await p.locator("#answer-content .citation-copy").first().click();
          await p.locator("#question").focus();
          await p.evaluate(() =>
            window.rejectClipboard(new Error("permission denied fixture")),
          );
          await p.waitForSelector(".citation-copy-text");
          ok(
            "Later rejection does not take focus from the question",
            await p
              .locator("#question")
              .evaluate((n) => n === document.activeElement),
          );
          ok(
            "Manual-copy alternative still exists",
            await p.locator(".citation-copy-text").isVisible(),
          );
          await p.locator("#answer-content .citation-copy").first().click();
          await p.getByRole("tab", { name: "Sources 03" }).click();
          await p.locator("#source-filter").focus();
          await p.evaluate(() =>
            window.rejectClipboard(new Error("permission denied fixture")),
          );
          await p.waitForTimeout(30);
          ok(
            "Hidden-view failure does not move source-filter focus",
            await p
              .locator("#source-filter")
              .evaluate((n) => n === document.activeElement),
          );
        },
      ),
    () =>
      test(
        "U07",
        "Skip-link and history focus integrity",
        "Skipping navigation must preserve the active workspace; history must not leave focus inside hidden content.",
        [
          "Skip-to-main hash routed back to Ask; intercept the skip link without changing workspace/history and repair focus when history hides a focused panel.",
        ],
        async (p, ok) => {
          await ready(p);
          await p.getByRole("tab", { name: "Sources 03" }).click();
          await p.locator(".skip-link").focus();
          await p.keyboard.press("Enter");
          ok(
            "Skip link preserves Sources route and focuses main",
            (await p.locator("#tab-sources").getAttribute("aria-selected")) ===
              "true" &&
              (await p
                .locator("#workspace")
                .evaluate((n) => n === document.activeElement)) &&
              p.url().endsWith("#sources"),
          );
          await p.getByRole("tab", { name: "Ask 01" }).click();
          await p.locator("#question").focus();
          await p.goBack();
          await p.waitForFunction(
            () =>
              document
                .querySelector("#tab-sources")
                .getAttribute("aria-selected") === "true",
          );
          ok(
            "Back focuses the visible source tab rather than hidden question",
            await p
              .locator("#tab-sources")
              .evaluate((n) => n === document.activeElement),
          );
          await p.locator("#tab-sources").press("Home");
          ok(
            "Tab Home remains functional after history movement",
            (await p.locator("#tab-ask").getAttribute("aria-selected")) ===
              "true",
          );
        },
      ),
    () =>
      test(
        "U08",
        "Late operations across workspaces",
        "Delayed query/source completion must preserve the user’s newer navigation, filter and focus.",
        [
          "No late query navigation takeover; added a source-opening sequence/visible-workspace guard while fixing snapshot navigation.",
        ],
        async (p, ok) => {
          await ready(p);
          let release;
          const hold = new Promise((r) => (release = r));
          await p.route("**/api/query", async (r) => {
            await hold;
            await r.fulfill({ json: query });
          });
          await p.locator("#ask-button").click();
          await p.getByRole("tab", { name: "Sources 03" }).click();
          await p.locator("#source-filter").fill("device");
          release();
          await p.waitForFunction(
            () =>
              document.querySelector("#answer-status").textContent ===
              "SOURCE MATCH",
          );
          ok(
            "Background result does not change the active Sources workspace",
            (await p.locator("#tab-sources").getAttribute("aria-selected")) ===
              "true",
          );
          ok(
            "Background result does not replace the filter or focus",
            (await p.locator("#source-filter").inputValue()) === "device" &&
              (await p
                .locator("#source-filter")
                .evaluate((n) => n === document.activeElement)),
          );
          ok(
            "Completed result retains its exact submitted question",
            (await p.locator(".answer-question").first().textContent()) ===
              query.question,
          );
        },
      ),
    () =>
      test(
        "U09",
        "Long bilingual source content",
        "Contract-sized paragraphs and unbroken bilingual headings must remain readable, not merely hide page overflow.",
        [
          "Found a 1605px heading clipped inside a 177px box; enabled safe wrapping for long source/collection headings.",
        ],
        async (p, ok) => {
          const d = clone(docs);
          d.documents[0].title = "A".repeat(180);
          d.documents[0].title_ar = "العربية".repeat(60);
          d.documents[0].text =
            "English evidence paragraph.\n\nفقرة عربية من المصدر.\n\n"
              .repeat(400)
              .slice(0, 20000);
          await p.route("**/api/documents", (r) => r.fulfill({ json: d }));
          await p.setViewportSize({ width: 320, height: 900 });
          await p.goto(base + "/#sources");
          await p.waitForSelector(".source-document");
          ok(
            "Long heading wraps instead of being clipped",
            await p
              .locator(".source-document h2")
              .first()
              .evaluate((n) => n.scrollWidth <= n.clientWidth + 1),
          );
          await p.locator(".source-document summary").first().click();
          ok(
            "Arabic paragraphs retain language and direction",
            (await p.locator('.source-document[open] p[lang="ar"]').count()) >
              0,
          );
          ok(
            "Large source text remains entirely present",
            (await p
              .locator(".source-document[open] .source-text")
              .textContent()) ===
              d.documents[0].text
                .split(/\n\s*\n/)
                .filter((x) => x.trim())
                .join(""),
          );
          ok(
            "Expanded source stays within 320px page width",
            await p.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
          );
        },
      ),
    () =>
      test(
        "U10",
        "Text-spacing and text-enlargement reflow",
        "Combine 200% text sizing with generous spacing at 320px and inspect all three populated workspaces.",
        [
          "Reproduced 555px horizontal overflow; made controls, headings, mobile collection stats and pipeline layout wrap.",
        ],
        async (p, ok) => {
          await p.setViewportSize({ width: 320, height: 900 });
          await p.route("**/api/evaluation", (r) =>
            r.fulfill({ json: report }),
          );
          await ready(p);
          await ask(p);
          await p.getByRole("tab", { name: "Evaluation 02" }).click();
          await p.waitForSelector(".metric-card");
          await p.getByRole("tab", { name: "Ask 01" }).click();
          await p.evaluate(() => {
            const n = [...document.querySelectorAll("body *")],
              f = n.map((x) => parseFloat(getComputedStyle(x).fontSize));
            n.forEach((x, i) => {
              x.style.fontSize = f[i] * 2 + "px";
              x.style.lineHeight = "1.5";
              x.style.letterSpacing = ".12em";
              x.style.wordSpacing = ".16em";
            });
          });
          for (const width of [320, 390, 640]) {
            await p.setViewportSize({ width, height: 900 });
            for (const name of ["Ask 01", "Evaluation 02", "Sources 03"]) {
              await p.getByRole("tab", { name }).click();
              ok(
                "200% text and spacing has no page overflow at " +
                  width +
                  ": " +
                  name,
                await p.evaluate(
                  () => document.documentElement.scrollWidth <= innerWidth,
                ),
              );
            }
          }
          ok(
            "Source search remains usable with enlarged text",
            await p.locator("#source-filter").isVisible(),
          );
        },
      ),
    () =>
      test(
        "U11",
        "Operating-system forced colors",
        "Selected navigation, custom checkboxes and metric boundaries must remain distinguishable without author colors or shadows.",
        [
          "Forced colors removed the active-tab shadow; added a system-color outline/underline and native checkbox appearance.",
        ],
        async (p, ok) => {
          await p.emulateMedia({ forcedColors: "active" });
          await ready(p);
          ok(
            "Selected tab has a structural forced-color outline",
            await p
              .locator("#tab-ask")
              .evaluate(
                (n) =>
                  getComputedStyle(n).outlineStyle === "solid" &&
                  parseFloat(getComputedStyle(n).outlineWidth) >= 2,
              ),
          );
          ok(
            "Unselected tab does not impersonate selection",
            await p
              .locator("#tab-sources")
              .evaluate((n) => getComputedStyle(n).outlineStyle === "none"),
          );
          ok(
            "Checkbox uses native appearance in forced colors",
            await p
              .locator("#generate")
              .evaluate((n) => getComputedStyle(n).appearance === "auto"),
          );
        },
      ),
    () =>
      test(
        "U12",
        "Reduced-motion behavior",
        "Loading animations and source scrolling must respect the OS motion preference during a real interaction.",
        ["Existing reduced-motion behavior passed; retained it."],
        async (p, ok) => {
          await p.emulateMedia({ reducedMotion: "reduce" });
          await ready(p);
          let release;
          const hold = new Promise((r) => (release = r));
          await p.route("**/api/query", async (r) => {
            await hold;
            await r.fulfill({ json: query });
          });
          await p.locator("#ask-button").click();
          await p.waitForSelector(".skeleton-line");
          ok(
            "Skeleton animation is disabled",
            await p
              .locator(".skeleton-line")
              .first()
              .evaluate((n) => getComputedStyle(n).animationName === "none"),
          );
          ok(
            "Button animation is disabled",
            await p
              .locator("#ask-button svg")
              .evaluate((n) => getComputedStyle(n).animationName === "none"),
          );
          ok(
            "Page scroll is not smooth",
            await p.evaluate(
              () =>
                getComputedStyle(document.documentElement).scrollBehavior ===
                "auto",
            ),
          );
          release();
          await p.waitForSelector(".citation-open");
          await p.locator(".citation-open").first().click();
          await p.waitForFunction(
            () => document.activeElement.tagName === "SUMMARY",
          );
          ok("Source opens with keyboard focus under reduced motion", true);
        },
      ),
    () =>
      test(
        "U13",
        "Partial outage and cross-view recovery",
        "Offline boot, restored sources/status and an independent evaluation outage must not falsely enable generation or break retrieval.",
        [
          "Offline status now explicitly clears/disables model selection; recovery remains independent across views.",
        ],
        async (p, ok) => {
          await p.route("**/api/**", (r) => r.abort());
          await p.goto(base + "/#sources");
          await p.waitForSelector(".connection-badge.offline");
          ok(
            "Unknown model state cannot leave generation enabled",
            (await p.locator("#generate").isDisabled()) &&
              !(await p.locator("#generate").isChecked()),
          );
          await p.unroute("**/api/**");
          await p
            .getByRole("button", { name: "Retry loading sources" })
            .click();
          await p.waitForSelector(".connection-badge.connected");
          ok(
            "Sources and server status recover",
            (await p.locator(".source-document").count()) === 16,
          );
          await p.route("**/api/evaluation", (r) =>
            r.fulfill({
              status: 503,
              json: { error: "evaluation unavailable fixture" },
            }),
          );
          await p.getByRole("tab", { name: "Evaluation 02" }).click();
          await p.waitForSelector("#evaluation-error:not([hidden])");
          ok(
            "Evaluation failure leaves retry available",
            await p.locator("#run-evaluation").isEnabled(),
          );
          await p.getByRole("tab", { name: "Ask 01" }).click();
          await ask(p);
          ok("Retrieval still works despite evaluation outage", true);

          // The question can succeed while its source collection is offline.
          await p.route("**/api/documents", (r) =>
            r.fulfill({ status: 503, json: { error: "Handbook offline" } }),
          );
          await p.reload();
          await p.waitForSelector("#sources-error:not([hidden])", { state: "attached" });
          await ask(p);
          await p.locator("#answer-content .citation-open").first().click();
          const retry = p.getByRole("button", { name: "Retry loading sources" });
          await retry.waitFor();
          ok(
            "An unavailable collection does not report a false citation mismatch",
            (await p.locator("#sources-error").textContent()) === "Handbook offline",
          );
          await p.unroute("**/api/documents");
          await retry.click();
          await p.waitForSelector('.source-document[open][data-source-id="SEC-01"]');
          ok(
            "Retry rechecks the requested citation against the recovered collection",
            !(await p.locator("#sources-error").isVisible()),
          );

          // Reading a citation is an intent, not a permanent focus target.
          for (const action of ["filter", "switch", "retry"]) {
            await p.route("**/api/documents", (r) =>
              r.fulfill({ status: 503, json: { error: "Handbook offline" } }),
            );
            await p.goto(base + "/#ask");
            await p.reload();
            await p.waitForSelector("#retry-sources", { state: "attached" });
            await ask(p);
            let release;
            const gate = new Promise((resolve) => { release = resolve; });
            if (action !== "retry") {
              await p.unroute("**/api/documents");
              await p.route("**/api/documents", async (r) => { await gate; await r.continue(); });
            }
            try {
              await p.locator("#answer-content .citation-open").first().click();
              if (action === "retry") await retry.waitFor();
              else await p.waitForSelector('#sources-content[aria-busy="true"]');
              if (action !== "filter") {
                await p.locator("#tab-ask").click();
                await p.locator("#tab-sources").click();
              }
              if (action === "filter") await p.locator("#source-filter").fill("SEC");
              if (action === "retry") {
                await p.unroute("**/api/documents");
                await retry.click();
              }
            } finally { release(); }
            await p.waitForSelector(".source-document");
            await p.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
            ok(
              "A later " + action + " leaves the stale citation closed",
              !(await p.locator(".source-document[open]").count()) &&
                (action !== "filter" || await p.locator("#source-filter").evaluate(field => field === document.activeElement && field.value === "SEC")),
            );
            await p.unroute("**/api/documents");
          }
        },
      ),
    () =>
      test(
        "U14",
        "IME composition and editing shortcuts",
        "An unfinished composition must not submit; the same shortcut must work after composition is committed.",
        [
          "Reproduced Ctrl+Enter submitting during composition; added composition/keyCode guards.",
        ],
        async (p, ok) => {
          await ready(p);
          let submitted = 0;
          p.on("request", (r) => {
            if (r.url() === base + "/api/query") submitted++;
          });
          await p
            .locator("#question")
            .dispatchEvent("keydown", {
              key: "Enter",
              ctrlKey: true,
              isComposing: true,
            });
          await p.waitForTimeout(25);
          ok("Unfinished composition sends no query", submitted === 0);
          await p
            .locator("#question")
            .dispatchEvent("keydown", {
              key: "Enter",
              ctrlKey: true,
              isComposing: false,
            });
          await p.waitForFunction(
            () =>
              document.querySelector("#answer-status").textContent ===
              "SOURCE MATCH",
          );
          ok("Committed Ctrl+Enter submits exactly once", submitted === 1);
        },
      ),
    () =>
      test(
        "U15",
        "JavaScript-unavailable question privacy",
        "Without the client script, form submission must not place question text in a GET URL or expose an active unusable control.",
        [
          "Reproduced native GET submission containing the question; disabled controls until boot and made fallback form transport POST.",
        ],
        async (p, ok) => {
          const ctx = await browser.newContext({
            javaScriptEnabled: false,
            reducedMotion: "reduce",
          });
          const n = await ctx.newPage();
          try {
            await n.goto(base);
            ok(
              "Question submission is disabled without JavaScript",
              (await n.locator("#ask-button").isDisabled()) &&
                (await n.locator("#compare-button").isDisabled()),
            );
            ok(
              "HTML fallback never defaults to GET",
              (await n.locator("#query-form").getAttribute("method")) ===
                "post",
            );
            ok(
              "No-script notice explains safe disabled state",
              (await n.locator("noscript").textContent()).includes(
                "Questions stay in this page",
              ),
            );
            await n.locator("#question").fill("synthetic-private-question");
            ok(
              "Typing does not put question in the URL",
              !n.url().includes("synthetic-private-question"),
            );
          } finally {
            await ctx.close();
          }
          await ready(p);
          ok(
            "Normal client boot enables controls",
            (await p.locator("#ask-button").isEnabled()) &&
              (await p.locator("#compare-button").isEnabled()),
          );
        },
      ),
  ];
  for (let i = 0; i < jobs.length; i += 3)
    await Promise.all(jobs.slice(i, i + 3).map((job) => job()));
  results.sort((a, b) => a.id.localeCompare(b.id));
  return results;
}
