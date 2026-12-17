#!/usr/bin/env node
/** Optional, local-only browser review. No package install or browser download is performed. */
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import { access, readFile, writeFile } from "node:fs/promises";
import { constants } from "node:fs";
import { resolve, dirname, basename } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { runFineReviews } from "../tests/browser/fine_contracts.mjs";
import { runV03Regression } from "../tests/browser/regression_v03.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
if (process.argv.includes("--help")) {
  console.log(`Usage: node scripts/browser_review.mjs [--output PATH]
Optional dev tooling only; Python application runtime has no required dependencies.
SANAD_PLAYWRIGHT_MODULE  Existing Playwright package directory or resolvable module name.
SANAD_BROWSER_ENGINE    chromium (default), firefox, or webkit; already installed only.
SANAD_BROWSER_EXECUTABLE  Optional existing browser executable for the selected engine.
SANAD_PYTHON            Existing Python executable (default: python3).
SANAD_PDFTOTEXT         Optional installed pdftotext executable; default PATH lookup.
The harness starts and stops its own loopback server on an OS-assigned ephemeral port.
No external service, system clipboard, persistent browser profile, install or download.
FU07 checks keyboard and role behavior on every engine. FU02 requires Chromium CDP.
Firefox and WebKit report FU02 as unsupported. Only applicable checks determine exit status.
Uninstalled requested dependencies/engines and failing checks exit nonzero.`);
  process.exit(0);
}
const args = process.argv.slice(2);
if (args.length && (args.length !== 2 || args[0] !== "--output"))
  throw new Error("Use --help or --output PATH.");
const output = resolve(root, args[1] || "artifacts/ui-v04-qa.json");
const require = createRequire(import.meta.url);
let playwright;
try {
  playwright = require(process.env.SANAD_PLAYWRIGHT_MODULE || "playwright");
} catch {
  throw new Error(
    "Existing Playwright not found. Set SANAD_PLAYWRIGHT_MODULE; this harness never installs packages.",
  );
}
const engine = process.env.SANAD_BROWSER_ENGINE || "chromium";
if (!["chromium", "firefox", "webkit"].includes(engine))
  throw new Error("Unsupported SANAD_BROWSER_ENGINE.");
const executable =
  process.env.SANAD_BROWSER_EXECUTABLE || playwright[engine].executablePath();
try {
  await access(executable, constants.X_OK);
} catch {
  throw new Error(
    "Requested browser is not already installed/executable. Set SANAD_BROWSER_EXECUTABLE; no download was attempted.",
  );
}

let server,
  browser,
  serverError = "",
  base;
const started = new Date().toISOString();
const staticFiles = [
  "sanad/static/app.js",
  "sanad/static/index.html",
  "sanad/static/style.css",
];
const shippedFiles = [
  "scripts/browser_review.mjs",
  "tests/browser/fine_contracts.mjs",
  "tests/browser/regression_v03.mjs",
];
async function hashes(paths) {
  return Object.fromEntries(
    await Promise.all(
      paths.map(async (path) => [
        path,
        createHash("sha256")
          .update(await readFile(resolve(root, path)))
          .digest("hex"),
      ]),
    ),
  );
}
const startingHashes = await hashes([...staticFiles, ...shippedFiles]);
async function stop() {
  if (browser) {
    await browser.close();
    browser = null;
  }
  if (server && server.exitCode === null) {
    const exited = once(server, "exit");
    server.kill("SIGTERM");
    const timer = setTimeout(() => server.kill("SIGKILL"), 3000);
    try {
      await exited;
    } finally {
      clearTimeout(timer);
    }
  }
}
for (const signal of ["SIGINT", "SIGTERM"])
  process.once(signal, () => {
    stop().finally(() => process.exit(signal === "SIGINT" ? 130 : 143));
  });
try {
  server = spawn(
    process.env.SANAD_PYTHON || "python3",
    ["-m", "sanad.server", "--port", "0"],
    { cwd: root, stdio: ["ignore", "pipe", "pipe"] },
  );
  base = await new Promise((resolveBase, reject) => {
    let stdout = "";
    const timer = setTimeout(
      () => reject(new Error("Isolated server startup timed out.")),
      15000,
    );
    server.stderr.on("data", (chunk) => {
      serverError = (serverError + chunk).slice(-4000);
    });
    server.once("error", (error) => {
      clearTimeout(timer);
      reject(error);
    });
    server.once("exit", (code) => {
      clearTimeout(timer);
      reject(new Error(`Isolated server exited ${code}: ${serverError}`));
    });
    server.stdout.on("data", (chunk) => {
      stdout += chunk;
      const match = stdout.match(
        /Sanad is available at (http:\/\/127\.0\.0\.1:(\d+))/,
      );
      if (match) {
        clearTimeout(timer);
        if (match[2] === "8767")
          reject(new Error("Reserved frozen port refused."));
        else resolveBase(match[1]);
      }
    });
  });
  browser = await playwright[engine].launch({
    executablePath: executable,
    headless: true,
  });
  const results = [
    ...(await runFineReviews({ browser, base, root, engine })),
    ...(await runV03Regression({ browser, base, root })),
  ];
  const endingHashes = await hashes([...staticFiles, ...shippedFiles]);
  const stable =
    JSON.stringify(startingHashes) === JSON.stringify(endingHashes);
  const newReviews = results.filter((item) => item.kind === "new_review");
  const regressions = results.filter((item) => item.kind === "regression");
  const unsupported = results.filter((item) => item.status === "unsupported");
  // Only FU02 has a capability exemption. Missing or duplicate groups must fail too.
  const expectedGap = engine !== "chromium";
  const expectedGroups = [
    "REG01",
    ...Array.from({ length: 15 }, (_, i) => "V03-U" + String(i + 1).padStart(2, "0")),
  ];
  const coverage =
    newReviews
      .map((item) => item.id)
      .sort()
      .join(",") === "FU01,FU02,FU03,FU04,FU05,FU06,FU07" &&
    regressions
      .map((item) => item.id)
      .sort()
      .join(",") === expectedGroups.join(",") &&
    results.length === newReviews.length + regressions.length &&
    unsupported.length === Number(expectedGap) &&
    unsupported.every(
      (item) =>
        item.id === "FU02" && item.passed === null && !item.checks.length && item.reason,
    );
  const applicable = results.filter((item) => item.status !== "unsupported");
  const applicablePassed =
    stable &&
    coverage &&
    applicable.every(
      (item) =>
        item.passed === true &&
        item.checks.length > 0 &&
        item.checks.every((check) => check.passed === true),
    );
  const report = {
    schema: 1,
    started_at: started,
    tested_at: new Date().toISOString(),
    scope:
      "Fine UI contracts after v0.3; not 200 reviews per area or a conformance audit",
    new_review_scopes: newReviews.length,
    applicable_new_review_scopes: newReviews.length - unsupported.length,
    unsupported_scopes: unsupported.map(({ id, reason }) => ({ id, reason })),
    expected_scope_coverage: coverage,
    completed_new_review_scopes: newReviews.filter((item) => item.passed)
      .length,
    regression_groups: regressions.length,
    passed_regression_groups: regressions.filter((item) => item.passed).length,
    assertion_count: results.reduce((n, item) => n + item.checks.length, 0),
    all_passed: applicablePassed && !unsupported.length,
    all_applicable_passed: applicablePassed,
    source_unchanged_during_run: stable,
    file_sha256: endingHashes,
    environment: {
      engine,
      browser_version: browser.version(),
      executable_name: basename(executable),
      server: base,
      headless: true,
      ephemeral_contexts: true,
      native_input: false,
      screen_reader: false,
      system_clipboard_access: false,
    },
    limits: [
      "Assertions and regressions are not additional review scopes.",
      "FU07 exercises Playwright role and name queries, keyboard input and DOM values. It does not test a screen reader or native accessibility tree.",
      engine === "chromium"
        ? "FU02 inspects the Chromium accessibility tree through CDP. Print checks include a headless PDF."
        : "No CDP accessibility tree or PDF generation on this engine. Print checks cover CSS only.",
      "No physical printer or native print dialog is tested.",
      "No Safari or alternate engine is inferred from Chromium. Select an already-installed engine explicitly for a separate run.",
      "Adversarial data and clipboard operations are isolated fixtures. Ordinary query, comparison and verification use the local server.",
      "No model inference, paid services, remote requests, browser downloads, screenshot uploads or publication.",
    ],
    reviews: results,
  };
  await writeFile(output, JSON.stringify(report, null, 2) + "\n");
  if (!stable) console.error("FAIL: Source files changed during the run.");
  if (!coverage) console.error("FAIL: Unexpected review coverage.");
  console.log(
    `${report.completed_new_review_scopes}/${report.applicable_new_review_scopes} applicable new review scopes passed; ` +
      `${report.passed_regression_groups}/${report.regression_groups} regression groups passed; ` +
      `${report.assertion_count} assertions; ${applicablePassed ? "PASS (applicable checks)" : "FAIL"}\n` +
      unsupported.map(({ id, reason }) => `${id} UNSUPPORTED: ${reason}\n`).join("") + output,
  );
  if (!applicablePassed) process.exitCode = 1;
} finally {
  await stop();
}
