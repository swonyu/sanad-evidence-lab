/** Fine UI scopes and regressions. Assertions are not counted as review scopes. */
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
const clone = (value) => structuredClone(value);

export async function runFineReviews({ browser, base, root, engine }) {
  const setup = await browser.newContext();
  const get = async (path) => {
    const r = await setup.request.get(base + path);
    if (!r.ok()) throw new Error(`${path}: ${r.status()}`);
    return r.json();
  };
  const status = await get("/api/status");
  const docs = await get("/api/documents");
  const queryResponse = await setup.request.post(base + "/api/query", {
    data: {
      question: "How soon must a lost device be reported?",
      algorithm: "hybrid",
      generate: false,
      top_k: 3,
    },
  });
  if (!queryResponse.ok()) throw new Error("Baseline query failed.");
  const query = await queryResponse.json();
  // Stable local synthetic report fixture, not a new measurement or a POST that saves a report.
  const report = JSON.parse(
    await readFile(resolve(root, "artifacts/evaluation.json"), "utf8"),
  );
  if (report.corpus_fingerprint !== status.corpus.fingerprint)
    throw new Error(
      "Report fixture corpus does not match this checkout. Run core evaluation first.",
    );
  await setup.close();
  const results = [];
  const ready = async (p, hash = "") => {
    await p.goto(base + "/" + hash);
    await p.waitForSelector(".connection-badge.connected");
    await p.waitForFunction(
      () => document.querySelectorAll(".source-document").length > 0,
    );
  };
  const ask = async (p) => {
    await p.locator("#ask-button").click();
    await p.waitForFunction(
      () =>
        document.querySelector("#answer-status").textContent === "SOURCE MATCH",
    );
  };
  const evaluation = async (p, fixture = report) => {
    await p.route("**/api/evaluation", (r) => r.fulfill({ json: fixture }));
    await ready(p, "#evaluation");
    await p.waitForSelector(".metric-card");
  };
  const ax = async (p) => {
    if (engine !== "chromium")
      throw new Error(
        "This scope requires actual Chromium CDP accessibility evidence; not claimed for other engines.",
      );
    const cdp = await p.context().newCDPSession(p);
    try {
      return (await cdp.send("Accessibility.getFullAXTree")).nodes.filter(
        (n) => !n.ignored,
      );
    } finally {
      await cdp.detach();
    }
  };
  const prop = (node, key) =>
    node?.properties?.find((item) => item.name === key)?.value?.value;
  async function review(id, title, contract, body, kind = "new_review") {
    const item = { id, title, contract, kind, checks: [], passed: false };
    if (id === "FU02" && ["firefox", "webkit"].includes(engine)) {
      const reason = "Playwright CDP accessibility inspection requires Chromium.";
      results.push({ ...item, status: "unsupported", reason, passed: null });
      return;
    }
    const context = await browser.newContext({
      viewport: { width: 1280, height: 900 },
      reducedMotion: "reduce",
      acceptDownloads: true,
    });
    const outside = [],
      errors = [];
    await context.route("**/*", (route) => {
      const url = route.request().url();
      if (
        url.startsWith(base + "/") ||
        url.startsWith("blob:") ||
        url.startsWith("data:")
      )
        return route.continue();
      outside.push(new URL(url).origin);
      return route.abort();
    });
    // All copy behavior is confined to this disposable context, never the OS clipboard.
    await context.addInitScript(() => {
      window.qaCopied = [];
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: {
          writeText: async (text) => {
            window.qaCopied.push(text);
          },
        },
      });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(7000);
    page.on("pageerror", (e) => errors.push(e.message));
    const check = (name, passed, observed) =>
      item.checks.push({
        name,
        passed: Boolean(passed),
        ...(observed === undefined ? {} : { observed }),
      });
    try {
      await body(page, check, item);
    } catch (e) {
      item.error = e?.message || String(e) || "Review threw an empty error";
    } finally {
      check("No unhandled browser exception", errors.length === 0, errors);
      check("No outbound browser request", outside.length === 0, outside);
      await context.close();
      item.passed = !item.error && item.checks.every((c) => c.passed);
      results.push(item);
      console.log(
        `${id} ${item.passed ? "PASS" : "FAIL"} ${title}${item.error ? ": " + item.error : ""}`,
      );
      for (const c of item.checks.filter((c) => !c.passed))
        console.log("  FAIL: " + c.name);
    }
  }

  await review(
    "FU01",
    "Distinct action names and visible labels",
    "Duplicate source titles must not make different source actions indistinguishable; accessible names must follow visible action/state labels.",
    async (p, check) => {
      const fixture = clone(query);
      fixture.citations = docs.documents.slice(0, 2).map((d, i) => ({
        ...d,
        title: "Duplicate policy title",
        title_ar: "",
        rank: i + 1,
        score: 0.5,
      }));
      await p.route("**/api/query", (r) => r.fulfill({ json: fixture }));
      await p.route("**/api/verify-citation", (r) =>
        r.fulfill({
          json: {
            verified: true,
            source_id: r.request().postDataJSON().source_id,
            scope: "loaded_corpus_snapshot",
            corpus_fingerprint: fixture.trace.corpus_fingerprint,
          },
        }),
      );
      await ready(p);
      await ask(p);
      for (const [selector, actions] of [
        [".citation-open", ["Read source"]],
        [".citation-copy", ["Copy citation", "Verify source"]],
      ]) {
        const cards = await p.locator("#answer-content .citation").evaluateAll(
          (nodes, query) =>
            nodes.map((card) =>
              Array.from(card.querySelectorAll(query), (button) => ({
                name: button.getAttribute("aria-label"),
                visible: button.textContent.replace(" ↗", ""),
              })),
            ),
          selector,
        );
        const names = cards.flat();
        check(
          `${selector} names include the source ID and distinguish duplicate titles`,
          cards.length === fixture.citations.length &&
            cards.every((buttons, i) =>
              buttons.length === actions.length &&
              actions.every((action) =>
                buttons.some((button) =>
                  button.visible === action &&
                  button.name === `${action}: ${fixture.citations[i].id} · ${fixture.citations[i].title}`,
                ),
              ),
            ) &&
            new Set(names.map((n) => n.name)).size === names.length,
          names,
        );
        check(
          `${selector} accessible names contain visible labels`,
          names.every((n) => n.name.includes(n.visible)),
          names,
        );
      }
      const verify = p
        .locator("#answer-content .citation")
        .first()
        .locator("button")
        .nth(2);
      await verify.click();
      await p.waitForSelector('.verification-feedback[data-state="matched"]');
      check(
        "Successful verification state is present in the accessible name",
        (await verify.getAttribute("aria-label")).includes(
          await verify.textContent(),
        ),
      );
      const copy = p
        .locator("#answer-content .citation")
        .first()
        .locator("button")
        .nth(1);
      await copy.click();
      check(
        "Successful copy state is present in the accessible name",
        (await copy.getAttribute("aria-label")).includes(
          await copy.textContent(),
        ),
      );
      if (engine === "chromium") {
        const tree = await ax(p);
        const names = tree
          .filter(
            (n) =>
              n.role.value === "button" &&
              n.name.value.includes("Duplicate policy title"),
          )
          .map((n) => n.name.value);
        check(
          "Actual accessibility tree distinguishes duplicate-title actions",
          names.length === 6 && new Set(names).size === 6,
          names,
        );
      }
      await p.route("**/api/compare", (r) =>
        r.fulfill({
          json: {
            question: fixture.question,
            generation_used: false,
            results: ["bm25", "hybrid"].map((algorithm) => ({
              ...fixture,
              algorithm,
            })),
          },
        }),
      );
      await p.locator("#compare-button").click();
      await p.waitForSelector(".comparison-method");
      const comparisonNames = await p
        .locator(".comparison-source-actions button")
        .evaluateAll((nodes) =>
          nodes.map((n) => ({
            name: n.getAttribute("aria-label"),
            visible: n.textContent.replace(" ↗", ""),
          })),
        );
      check(
        "Comparison actions distinguish method and source while matching visible labels",
        comparisonNames.length === 12 &&
          new Set(comparisonNames.map((n) => n.name)).size === 12 &&
          comparisonNames.every((n) => n.name.includes(n.visible)),
        comparisonNames,
      );
      await p.unroute("**/api/verify-citation");
      let releaseFailure;
      const pendingFailure = new Promise((resolve) => {
        releaseFailure = resolve;
      });
      await p.route("**/api/verify-citation", async (r) => {
        await pendingFailure;
        await r.fulfill({
          status: 503,
          json: { error: "isolated verification outage" },
        });
      });
      await verify.click();
      await p.waitForSelector(
        '#answer-content .verification-feedback[data-state="pending"]',
      );
      check(
        "Pending verification label is exposed before completion",
        (await verify.getAttribute("aria-label")).startsWith("Verifying…:") &&
          (await verify.isDisabled()),
      );
      releaseFailure();
      await p.waitForSelector(
        '#answer-content .verification-feedback[data-state="error"]',
      );
      check(
        "Failed verification exposes retry label without losing source identity",
        (await verify.getAttribute("aria-label")).startsWith(
          "Retry verification:",
        ) &&
          (await verify.getAttribute("aria-label")).includes(
            fixture.citations[0].id,
          ),
      );
      const duplicateDocs = clone(docs);
      duplicateDocs.documents = fixture.citations.map((d) => ({
        ...d,
        section: "Same section",
        language: "en",
        version: "1",
      }));
      await p.route("**/api/documents", (r) =>
        r.fulfill({ json: duplicateDocs }),
      );
      await p.reload();
      await p.getByRole("tab", { name: "Sources 03" }).click();
      await p.waitForFunction(
        () => document.querySelectorAll(".source-document").length === 2,
      );
      const summaries = await p
        .locator(".source-document summary")
        .allTextContents();
      check(
        "Collapsed source summaries show unique IDs even with identical metadata",
        summaries.every((s, i) => s.includes(fixture.citations[i].id)) &&
          new Set(summaries).size === 2,
        summaries,
      );
    },
  );

  await review(
    "FU02",
    "Browser accessibility role and value semantics",
    "Inspect actual exposed roles, names, state and values, not merely DOM ARIA attributes.",
    async (p, check) => {
      await ready(p);
      let tree = await ax(p);
      const tabs = tree.filter((n) => n.role.value === "tab");
      check(
        "Browser exposes three tabs and exactly one selected tab",
        tabs.length === 3 &&
          tabs.filter((n) => prop(n, "selected") === true).length === 1,
      );
      check(
        "Hidden workspaces are absent from browser accessibility tree",
        tree
          .filter((n) => n.role.value === "tabpanel")
          .map((n) => n.name.value)
          .join("|") === "Ask 01",
      );
      const textbox = tree.find(
        (n) =>
          n.role.value === "textbox" &&
          n.name.value === "Your question in Arabic or English",
      );
      check(
        "Question name and editable value remain distinct",
        textbox?.value?.value === (await p.locator("#question").inputValue()) &&
          prop(textbox, "multiline") === true &&
          prop(textbox, "editable") === "plaintext",
      );
      await p.getByRole("tab", { name: "Sources 03" }).click();
      await p.locator(".source-document summary").first().press("Enter");
      tree = await ax(p);
      check(
        "Native source disclosure exposes expanded state",
        tree.some(
          (n) =>
            prop(n, "expanded") === true &&
            n.name?.value.includes(docs.documents[0].title),
        ),
      );
      await p.getByRole("tab", { name: "Ask 01" }).click();
      await p.evaluate(() => {
        navigator.clipboard.writeText = async () => {
          throw new Error("isolated denied fixture");
        };
      });
      await ask(p);
      await p
        .locator("#answer-content .citation")
        .first()
        .getByRole("button", { name: /^Copy citation:/ })
        .click();
      await p.waitForSelector(".citation-copy-text");
      tree = await ax(p);
      const manual = tree.find(
        (n) =>
          n.role.value === "textbox" && n.name.value.includes("manual copying"),
      );
      check(
        "Manual-copy field exposes read-only state and source metadata as value",
        prop(manual, "readonly") === true &&
          manual?.value?.value.includes("Source ID:") &&
          manual?.name?.value !== manual?.value?.value,
      );
      await p.route("**/api/evaluation", (r) => r.fulfill({ json: report }));
      await p.getByRole("tab", { name: "Evaluation 02" }).click();
      await p.waitForSelector(".case-section .case-table");
      tree = await ax(p);
      check(
        "Evaluation table exposes caption and column headers",
        tree.some(
          (n) =>
            n.role.value === "table" &&
            /Measured evaluation cases/.test(n.name.value),
        ) && tree.filter((n) => n.role.value === "columnheader").length >= 5,
      );
      check(
        "Method filter exposes its own name and selected value",
        tree.some(
          (n) =>
            n.role.value === "combobox" &&
            n.name.value === "Filter evaluation method" &&
            n.value?.value === "All methods",
        ),
      );
    },
  );

  await review(
    "FU03",
    "Download bytes, filename and URL lifecycle",
    "Actual downloaded bytes must equal the displayed report, remain JSON with bounded safe filenames, and release each object URL after dispatch.",
    async (p, check) => {
      const fixture = clone(report);
      fixture.created_at = "../".repeat(120) + "سند\\unsafe:name?";
      fixture.dataset.name = "Exact Arabic / English: سند ✓";
      await p.addInitScript(() => {
        const create = URL.createObjectURL.bind(URL),
          revoke = URL.revokeObjectURL.bind(URL);
        window.qaUrls = [];
        URL.createObjectURL = (blob) => {
          const url = create(blob);
          window.qaUrls.push({ url, type: blob.type, revoked: false });
          return url;
        };
        URL.revokeObjectURL = (url) => {
          const entry = window.qaUrls.find((item) => item.url === url);
          if (entry) entry.revoked = true;
          return revoke(url);
        };
      });
      await evaluation(p, fixture);
      for (let i = 0; i < 2; i++) {
        const pending = p.waitForEvent("download");
        await p.locator("#download-evaluation").click();
        const download = await pending;
        check(
          `Download ${i + 1} has no browser failure`,
          (await download.failure()) === null,
        );
        const contents = await readFile(await download.path(), "utf8");
        check(
          `Download ${i + 1} exactly preserves report bytes and newline`,
          contents === JSON.stringify(fixture, null, 2) + "\n",
        );
        const name = download.suggestedFilename();
        check(
          `Download ${i + 1} filename is safe, bounded and ends in .json`,
          /^sanad-evaluation-[a-zA-Z0-9_-]+\.json$/.test(name) &&
            name.length <= 120,
          { filename: name, length: name.length },
        );
      }
      check(
        "Temporary anchors are removed after dispatch",
        (await p.locator("a[download]").count()) === 0,
      );
      check(
        "Each Blob has JSON MIME type and a unique URL",
        await p.evaluate(
          () =>
            window.qaUrls.length === 2 &&
            new Set(window.qaUrls.map((x) => x.url)).size === 2 &&
            window.qaUrls.every((x) => x.type === "application/json"),
        ),
      );
      await p.waitForFunction(
        () => window.qaUrls.every((x) => x.revoked),
        null,
        { timeout: 12000 },
      );
      check(
        "Every dispatched object URL is revoked",
        await p.evaluate(() => window.qaUrls.every((x) => x.revoked)),
      );
    },
  );

  await review(
    "FU04",
    "Print layout preserves evidence columns",
    "Printing an active evaluation should keep all columns and source identifiers on the page, without silently clipping a horizontally scrollable table.",
    async (p, check, item) => {
      await evaluation(p);
      await p.setViewportSize({ width: 680, height: 1123 });
      await p.emulateMedia({ media: "print" });
      const bounds = await p
        .locator(".case-section .table-wrap")
        .evaluate((n) => ({
          width: n.clientWidth,
          scroll: n.scrollWidth,
          overflow: getComputedStyle(n).overflowX,
        }));
      check(
        "Print table does not need horizontal scrolling or clip columns",
        bounds.scroll <= bounds.width + 1 &&
          !["auto", "scroll", "hidden"].includes(bounds.overflow),
        bounds,
      );
      check(
        "Only the active workspace prints",
        (await p.locator(".workspace-panel:visible").count()) === 1 &&
          (await p.locator("#panel-evaluation").isVisible()),
      );
      check(
        "Print retains source-match caveat and case headers",
        (await p.locator(".notice-strip").isVisible()) &&
          (await p.locator(".case-section th").allTextContents()).includes(
            "SOURCE IDS",
          ),
      );
      if (engine === "chromium") {
        const pdf = await p.pdf({
          format: "A4",
          printBackground: true,
          preferCSSPageSize: true,
        });
        item.pdf_bytes = pdf.length;
        check(
          "Headless browser generates nonempty PDF bytes without upload",
          pdf.subarray(0, 5).toString() === "%PDF-" && pdf.length > 10000,
        );
        const extracted = spawnSync(
          process.env.SANAD_PDFTOTEXT || "pdftotext",
          ["-", "-"],
          { input: pdf, maxBuffer: 10 * 1024 * 1024, timeout: 15000 },
        );
        if (extracted.error?.code === "ENOENT" && !process.env.SANAD_PDFTOTEXT)
          item.pdf_text_extraction =
            "Not run: optional pdftotext is not installed.";
        else {
          const text = extracted.stdout?.toString("utf8") || "";
          check(
            "Actual generated PDF contains last-column header and last cases",
            extracted.status === 0 &&
              text.includes("LATENCY") &&
              report.results.every((r) => text.includes(r.cases.at(-1).id)),
            { extractor: "pdftotext", exit_code: extracted.status },
          );
          check(
            "Actual PDF retains synthetic accuracy caveat",
            text.includes("not proof of production accuracy"),
          );
        }
      } else
        item.pdf_generation = "Not available for this engine; CSS assertions only.";
      await p.emulateMedia({ media: "screen" });
      await p.getByRole("tab", { name: "Sources 03" }).click();
      const first = p.locator(".source-document").first();
      await first.locator("summary").click();
      const before = await first.locator(".source-text").textContent();
      await p.emulateMedia({ media: "print" });
      check(
        "Expanded source text remains complete in print layout",
        (await first.locator(".source-text").isVisible()) &&
          (await first.locator(".source-text").textContent()) === before,
      );
      await p.emulateMedia({ media: "screen" });
      check(
        "Print media does not alter source disclosure state",
        (await first.getAttribute("open")) !== null,
      );
      await printArabicEvidence(p, check, item, engine, docs, ask);
    },
  );

  await review(
    "FU05",
    "Short viewport keyboard reachability",
    "At 320 CSS-pixel height, keyboard focus on a long expanded source must stay within the visible viewport, and wide result tables must remain keyboard-scrollable.",
    async (p, check) => {
      const fixture = clone(docs);
      fixture.documents[0].text =
        "Synthetic long evidence paragraph.\n\n".repeat(160);
      await p.route("**/api/documents", (r) => r.fulfill({ json: fixture }));
      await ready(p, "#sources");
      await p.setViewportSize({ width: 568, height: 320 });
      const summary = p.locator(".source-document summary").first();
      await summary.focus();
      await summary.press("Enter");
      const inViewport = await summary.evaluate((n) => {
        const r = n.getBoundingClientRect();
        return {
          top: r.top,
          bottom: r.bottom,
          height: innerHeight,
          focused: n === document.activeElement,
        };
      });
      check(
        "Keyboard-expanded source summary remains visible and focused",
        inViewport.top >= 0 && inViewport.bottom <= 320 && inViewport.focused,
        inViewport,
      );
      await summary.press("Tab");
      check(
        "Next keyboard focus escapes the long disclosure and stays visible",
        await p.evaluate(() => {
          const r = document.activeElement.getBoundingClientRect();
          return (
            document.activeElement.tagName === "SUMMARY" &&
            r.top >= 0 &&
            r.bottom <= innerHeight
          );
        }),
      );
      await p.route("**/api/evaluation", (r) => r.fulfill({ json: report }));
      await p.getByRole("tab", { name: "Evaluation 02" }).click();
      await p.waitForSelector(".case-section .case-table");
      await p.locator(".challenge-details summary").click();
      for (const area of ["case-section", "challenge-details"]) {
        const table = p.locator("." + area + " .table-wrap");
        await table.focus();
        await table.press("ArrowRight");
        await p.waitForTimeout(200);
        check(
          area + " moves horizontally with the right arrow while the page stays still",
          await table.evaluate(n => n === document.activeElement && n.scrollLeft > 0 &&
            scrollX === 0 && document.documentElement.scrollWidth <= innerWidth),
        );
        await table.press("ArrowLeft");
        await p.waitForTimeout(200);
        check(
          area + " returns to the first column with the left arrow",
          await table.evaluate(n => n.scrollLeft === 0 && scrollX === 0),
        );
        await table.press("Tab");
        check(
          "Tab exits " + area + " without trapping focus",
          !(await table.evaluate((n) => n === document.activeElement)),
        );
      }
    },
  );

  await review(
    "FU06",
    "Portable browser runner fails closed",
    "The shipped optional runner must locate itself independently of cwd and reject missing dependencies/executables without installation or an apparent successful result.",
    async (_p, check) => {
      const script = resolve(root, "scripts/browser_review.mjs");
      const invoke = (args, env = {}) =>
        spawnSync(process.execPath, [script, ...args], {
          cwd: tmpdir(),
          env: { ...process.env, ...env },
          encoding: "utf8",
          timeout: 15000,
        });
      const help = invoke(["--help"]);
      check(
        "Shipped entrypoint works outside repository cwd",
        help.status === 0 && help.stdout.includes("ephemeral port"),
      );
      const missingModule = invoke([], {
        SANAD_PLAYWRIGHT_MODULE: "./deliberately-missing-sanad-qa-module",
      });
      check(
        "Missing dependency exits nonzero with explicit no-install guidance",
        missingModule.status !== 0 &&
          missingModule.stderr.includes("this harness never installs packages"),
      );
      const missingBrowser = invoke([], {
        SANAD_BROWSER_EXECUTABLE: resolve(
          root,
          "tests/browser/deliberately-missing-browser",
        ),
      });
      check(
        "Missing executable exits nonzero without downloading a browser",
        missingBrowser.status !== 0 &&
          missingBrowser.stderr.includes("no download was attempted"),
      );
      const invalid = invoke(["--unsupported"]);
      check(
        "Unexpected CLI argument fails rather than silently changing scope",
        invalid.status !== 0 &&
          invalid.stderr.includes("Use --help or --output PATH"),
      );
      const project = await readFile(resolve(root, "pyproject.toml"), "utf8");
      check(
        "Browser tooling does not alter zero-required-dependency Python runtime",
        /^dependencies = \[\]$/m.test(project),
      );
    },
  );

  await review(
    "FU07",
    "Keyboard navigation, named controls and values",
    "Use Playwright roles and real page state across engines. This does not inspect a platform accessibility tree or run a screen reader.",
    async (p, check) => {
      const by = (role, name) => p.getByRole(role, { name, exact: typeof name === "string" });
      const key = (value) => p.keyboard.press(value);
      const focused = (target) => target.evaluate((node) => node === document.activeElement);
      // Walk the actual tab order. locator.press() would focus the target for us.
      const reach = async (target, reverse = false) => {
        await target.waitFor();
        for (let i = 0; i < 24; i++) {
          if (await focused(target)) return;
          await key(reverse ? "Shift+Tab" : "Tab");
        }
        throw new Error(`Keyboard could not reach ${target}`);
      };
      const tabs = ["Ask 01", "Evaluation 02", "Sources 03"];
      const workspace = async (name) => {
        const selected = p.getByRole("tab", { selected: true });
        const stops = await p
          .getByRole("tab")
          .evaluateAll((nodes) =>
            nodes.filter((n) => n.tabIndex >= 0).map((n) => n === document.activeElement),
          );
        check(
          `${name} alone is selected, focused and exposes its workspace`,
          stops.length === 1 &&
            stops[0] &&
            (await selected.count()) === 1 &&
            (await focused(selected)) &&
            (await focused(by("tab", name))) &&
            (await p.getByRole("tabpanel").count()) === 1 &&
            (await by("tabpanel", name).isVisible()) &&
            (await p.getByRole("tabpanel", { includeHidden: true }).count()) === 3,
        );
      };
      await p.route("**/api/evaluation", (r) => r.fulfill({ json: report }));
      await ready(p);
      const list = by("tablist", "Workspace");
      check(
        "The workspace tab list exposes all three named tabs",
        (await list.getByRole("tab").count()) === 3 &&
          (await Promise.all(tabs.map((n) => by("tab", n).isVisible()))).every(Boolean),
      );
      await reach(by("tab", tabs[0]));
      await workspace(tabs[0]);
      await key("End");
      await workspace(tabs[2]);
      await reach(by("searchbox", "Filter source documents"));
      const details = p.locator("details").filter({
        has: by("heading", docs.documents[0].title),
      });
      await reach(details.locator("summary"));
      const body = details.locator(".source-body");
      const closed = await body.isHidden();
      await key("Enter");
      await body.waitFor();
      const opened = await details.evaluate((n) => n.open);
      await key("Space");
      await body.waitFor({ state: "hidden" });
      check(
        "Enter expands the source and Space collapses it",
        closed && opened && (await details.evaluate((n) => !n.open)),
      );
      await reach(by("tab", tabs[2]), true);
      await key("ArrowRight");
      await workspace(tabs[0]);
      const question = by("textbox", "Your question in Arabic or English");
      await reach(question);
      await key("Enter");
      await p.keyboard.insertText("اختبار");
      check(
        "The named question accepts multiline Arabic text",
        (await question.isEditable()) && (await question.inputValue()).includes("\nاختبار"),
      );
      await key("ControlOrMeta+a");
      const prompt = "How soon must a lost device be reported?";
      await p.keyboard.type(prompt);
      check("Keyboard input replaces the question", (await question.inputValue()) === prompt);
      await p.evaluate(() => {
        navigator.clipboard.writeText = async (value) => {
          window.qaCopied.push(value);
          throw new DOMException("Isolated clipboard denial", "NotAllowedError");
        };
      });
      await key("Control+Enter");
      const c = query.citations[0];
      await reach(by("button", `Copy citation: ${c.id} · ${c.title}`));
      await key("Enter");
      const manual = by(
        "textbox",
        `Source citation metadata for manual copying: ${c.id} · ${c.title}`,
      );
      await manual.waitFor();
      const metadata = `Source ID: ${c.id}\nTitle: ${c.title}\nVersion: ${c.version}\nSource SHA-256: ${c.source_sha256}\nCorpus fingerprint: ${query.trace.corpus_fingerprint}`;
      check(
        "Denied clipboard leaves exact citation metadata selected in a focused read-only field",
        (await p.evaluate(() => window.qaCopied.at(-1))) === metadata &&
          (await manual.inputValue()) === metadata &&
          (await focused(manual)) &&
          (await manual.evaluate(
            (n) => n.readOnly && n.selectionStart === 0 && n.selectionEnd === n.value.length,
          )),
      );
      await reach(by("tab", tabs[0]), true);
      await key("ArrowRight");
      await workspace(tabs[1]);
      const table = by("table", /^Measured evaluation cases/);
      await table.waitFor();
      const headers = ["QUESTION", "METHOD", "RESULT", "SOURCE IDS", "LATENCY"];
      const visible = await Promise.all(
        headers.map((name) => table.getByRole("columnheader", { name, exact: true }).isVisible()),
      );
      check(
        "Named cases table exposes the five column headers and hides Ask controls",
        (await table.getByRole("columnheader").count()) === headers.length &&
          visible.every(Boolean) &&
          (await question.count()) === 0 &&
          (await manual.count()) === 0,
      );
      const filter = by("combobox", "Filter evaluation method");
      await reach(filter);
      const selected = filter.getByRole("option", { selected: true });
      const rows = table.getByRole("row");
      check(
        "Method filter starts on All methods and shows every case",
        (await filter.inputValue()) === "all" &&
          (await selected.textContent()) === "All methods" &&
          (await rows.count()) === report.results.reduce((n, r) => n + r.cases.length, 1),
      );
      await key("b");
      check(
        "Keyboard typeahead selects BM25 and filters the table",
        (await filter.inputValue()) === "bm25" &&
          (await selected.textContent()).includes("BM25") &&
          (await rows.count()) ===
            report.results.find((r) => r.algorithm === "bm25").cases.length + 1,
      );
      await reach(by("tab", tabs[1]), true);
      await key("Home");
      await workspace(tabs[0]);
      check(
        "Returning to Ask hides evaluation controls and preserves the question",
        (await table.count()) === 0 &&
          (await filter.count()) === 0 &&
          (await question.inputValue()) === prompt,
      );
    },
  );

  await review(
    "REG01",
    "Earlier query and provenance flow",
    "Regression only: real local query, no-model comparison, source integrity, exact clipboard fixture, source navigation, invalid report retention and no-script privacy.",
    async (p, check) => {
      await ready(p);
      await ask(p);
      const card = p.locator("#answer-content .citation").first();
      const citation = query.citations[0];
      await card.getByRole("button", { name: /^Copy citation:/ }).click();
      check(
        "Exact citation copied without question",
        (await p.evaluate(() => window.qaCopied.at(-1))) ===
          `Source ID: ${citation.id}\nTitle: ${citation.title}\nVersion: ${citation.version}\nSource SHA-256: ${citation.source_sha256}\nCorpus fingerprint: ${query.trace.corpus_fingerprint}`,
      );
      await card
        .locator("button")
        .filter({ hasText: /^Verify source$/ })
        .click();
      await p.waitForSelector('.verification-feedback[data-state="matched"]');
      check(
        "Real integrity response retains relevance caveat",
        (await card.locator(".verification-feedback").textContent()).includes(
          "not authenticity or answer relevance",
        ),
      );
      await p.locator("#compare-button").click();
      await p.waitForSelector(".comparison-method");
      check(
        "Both comparison methods render",
        (await p.locator(".comparison-method").count()) === 2,
      );
      await card.locator(".citation-open").click();
      await p.waitForFunction(
        () => document.activeElement.tagName === "SUMMARY",
      );
      check(
        "Exact cited source opens with focus",
        (await p
          .locator(".source-document[open]")
          .getAttribute("data-source-id")) === citation.id,
      );
      await p.locator(".skip-link").focus();
      await p.keyboard.press("Enter");
      check(
        "Skip link preserves Sources workspace",
        p.url().endsWith("#sources") &&
          (await p
            .locator("#workspace")
            .evaluate((n) => n === document.activeElement)),
      );
      await p.route("**/api/evaluation", (r) => r.fulfill({ json: report }));
      await p.getByRole("tab", { name: "Evaluation 02" }).click();
      await p.waitForSelector(".metric-card");
      const before = await p.locator(".metric-card").first().textContent();
      const bad = clone(report);
      bad.results[0].metrics.recall_at_3 = 1.5;
      await p.route("**/api/evaluate", (r) => r.fulfill({ json: bad }));
      await p.locator("#run-evaluation").click();
      await p.waitForSelector("#evaluation-error:not([hidden])");
      check(
        "Invalid rerun preserves last valid report",
        (await p.locator(".metric-card").first().textContent()) === before &&
          (await p.locator("#download-evaluation").isEnabled()),
      );
      await ready(p);
      const field = p.locator("#question");
      for (const [lang, dir, prompt, detail] of [
        ["ar", "rtl", "متى يجهز حساب الموظف الجديد؟", "لجاهزية الحساب"],
        ["en", "ltr", "When will the new joiner account be ready?", "account to be ready"],
      ]) {
        await field.fill(prompt);
        await p.locator("#ask-button").click();
        const notice = p.locator(`#answer-content .timing-notice[lang="${lang}"][dir="${dir}"]`);
        await notice.waitFor({ state: "visible" });
        check(
          `Missing completion time is explicit before the ${lang} excerpt and announced`,
          (await notice.textContent()).includes(detail) &&
            (await p.locator("#live-announcement").textContent()) === (await notice.textContent()) &&
            (await p.locator("#answer-status").textContent()) === "TIMING UNCLEAR" &&
            (await p.locator("#answer-content .timing-notice + .answer-text").count()) === 1,
        );
        await p.locator("#compare-button").click();
        const warnings = p.locator(`.comparison-method .timing-notice[lang="${lang}"]`);
        await warnings.nth(1).waitFor({ state: "visible" });
        check(
          `Both comparison methods retain the ${lang} timing caveat`,
          (await warnings.allTextContents()).every((message) => message.includes(detail)),
        );
      }
      await field.fill("When do new joiners sign for their equipment?");
      await ask(p);
      check(
        "A dated handover clears the previous timing notice from the answer",
        (await p.locator("#answer-content .timing-notice").count()) === 0,
      );
      const noScript = await browser.newContext({ javaScriptEnabled: false });
      try {
        const n = await noScript.newPage();
        await n.goto(base);
        check(
          "No-script form remains disabled and POST-only",
          (await n.locator("#ask-button").isDisabled()) &&
            (await n.locator("#query-form").getAttribute("method")) === "post",
        );
      } finally {
        await noScript.close();
      }
    },
    "regression",
  );
  return results;
}

async function printArabicEvidence(p, check, item, engine, docs, ask) {
  const question = "وش اسوي لو اللابتوب ضاع؟";
  const source = docs.documents.find((doc) => doc.id === "SEC-01");
  const field = p.locator("#question");
  await p.getByRole("tab", { name: "Ask 01" }).click();
  await p.emulateMedia({ media: "print" });
  check("An empty workspace still prints the question form", await field.isVisible());
  await p.emulateMedia({ media: "screen" });
  await field.fill(question);
  await ask(p);
  await field.fill("Unsubmitted draft");
  await p.emulateMedia({ media: "print" });
  await p.evaluate(() => document.fonts.ready);
  const result = p.locator("#answer-content");
  check(
    "Print the submitted question and complete original passage without the next draft",
    !(await field.isVisible()) &&
      (await result.locator(".answer-question").innerText()) === question &&
      (await result.locator(".answer-text").innerText()) === source.text_ar &&
      (await result.locator(".citation-id").innerText()).includes(source.id),
  );
  check(
    "The Arabic answer and citation fit their print containers",
    await result.locator(".answer-text, .citation, .citation-id").evaluateAll(
      (nodes) => nodes.length === 3 && nodes.every((node) =>
        node.clientWidth > 0 && node.scrollWidth <= node.clientWidth + 1 &&
        node.clientHeight > 0 && node.scrollHeight <= node.clientHeight + 1),
    ),
  );
  await p.emulateMedia({ media: "screen" });
  await field.fill("   ");
  await p.locator("#ask-button").click();
  const error = p.locator("#query-error");
  await error.waitFor({ state: "visible" });
  await field.fill("Unsubmitted draft after validation");
  check("The replacement draft leaves the validation error visible", await error.isVisible());
  await p.emulateMedia({ media: "print" });
  check(
    "A validation error cannot print the draft or controls beside the earlier answer",
    !(await p.locator("#query-form").isVisible()) &&
      (await result.locator(".answer-question").innerText()) === question &&
      (await result.locator(".answer-text").innerText()) === source.text_ar,
  );
  if (engine === "chromium") {
    for (const format of ["A4", "Letter"]) {
      const pdf = await p.pdf({ format, printBackground: false });
      check(`${format} answer PDF generated`, pdf.subarray(0, 5).toString() === "%PDF-");
      const extracted = spawnSync(
        process.env.SANAD_PDFTOTEXT || "pdftotext", ["-", "-"],
        { input: pdf, maxBuffer: 10 * 1024 * 1024, timeout: 15000 },
      );
      if (extracted.error?.code === "ENOENT" && !process.env.SANAD_PDFTOTEXT) {
        item.answer_pdf_text = "Not run: optional pdftotext is not installed.";
        continue;
      }
      // Drop only the final page terminator. A blank last page is still a failure.
      const pages = (extracted.stdout?.toString("utf8") || "").replace(/\f$/, "").split("\f");
      const text = pages[0].replace(/\p{Bidi_Control}/gu, "").replace(/\s+/g, " ");
      check(
        `${format} keeps the Arabic answer searchable on one page`,
        extracted.status === 0 && pages.length === 1 &&
          ["اللابتوب", "خلال", "البلاغ", "لا تشارك", "60", "SEC-01", source.version]
            .every((term) => text.includes(term)) &&
          text.includes("not a verified answer") && !text.includes("Unsubmitted draft"),
        { pages: pages.length, exit_code: extracted.status },
      );
    }
  }
  await p.emulateMedia({ media: "screen" });
  check(
    "Leaving print restores the editor and unsent text",
    (await field.isVisible()) && (await error.isVisible()) &&
      (await field.inputValue()) === "Unsubmitted draft after validation",
  );
}
