import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import { chromium } from "playwright";

const origin = process.env.WORKBENCH_URL || "http://127.0.0.1:8000";
const browser = await chromium.launch();
const errors = [];
let visits = 0;
try {
  const dist = new URL("../dist/", import.meta.url);
  for (const file of await readdir(dist, { recursive: true })) {
    if (!/\.(js|css|html)$/.test(file)) continue;
    const asset = await readFile(
      new URL(file.replaceAll("\\", "/"), dist),
      "utf8",
    );
    assert.doesNotMatch(
      asset,
      /https?:\/\/(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com|fonts\.(?:googleapis|gstatic)\.com)/i,
    );
  }
  for (const [width, height] of [
    [1280, 800],
    [390, 844],
  ])
    for (const colorScheme of ["light", "dark"]) {
      const ctx = await browser.newContext({
        viewport: { width, height },
        colorScheme,
      });
      const page = await ctx.newPage();
      page.on("console", (msg) => {
        if (msg.type() === "error") errors.push(msg.text());
      });
      page.on("pageerror", (err) => errors.push(err.message));
      page.on("requestfailed", (req) =>
        errors.push("Failed request " + req.url()),
      );
      page.on("response", (res) => {
        if (res.status() >= 400) errors.push(res.status() + " " + res.url());
      });
      page.on("request", (req) => {
        if (!req.url().startsWith(origin) && !req.url().startsWith("data:"))
          errors.push("External " + req.url());
      });
      const planes = await (
        await ctx.request.get(origin + "/api/v1/vision/planes")
      ).json();
      for (const path of [
        "/",
        "/papers",
        "/lab",
        ...planes.planes.map((p) => "/planes/" + p.id),
        "/learn",
      ]) {
        await page.goto(origin + path);
        await page.locator("h1").waitFor();
        if (path === "/") {
          const trial = page.locator("#public-patch-trial");
          await trial.getByRole("table", {name: "Measured public task costs"}).waitFor();
          await trial.getByRole("table", {name: "Work-conserving queue measurements"}).waitFor();
          await trial.getByRole("table", {name: "Held-out repair policy costs"}).waitFor();
          await trial.getByText("Inspect calibration attempts").click();
          assert.equal(await trial.getByRole("table", {name: "Calibration task outcomes"}).locator("tbody tr").count(), 8);
          await trial.getByText("Inspect calibration attempts").click();
          await trial.getByText("Inspect patches and server counters").click();
          await trial.getByLabel("Measured policy").selectOption("evict");
          await trial.getByText(/bitcount .* run 1/).click();
          await trial.getByText(/Call 1: slot/).first().waitFor();
          await trial.getByText("Inspect patches and server counters").click();
          const replay = page.locator("#cache-retention");
          const week = replay.getByTestId("five-day-validation");
          await week
            .getByRole("table", { name: "Five-day policy win counts" })
            .waitFor();
          await week
            .getByLabel("Overlap reuse assumption")
            .selectOption("maximum_credit");
          await week.getByText("Inspect each validation day").click();
          assert.equal(
            await week
              .locator(
                "table[aria-label='Daily replay winners and switch points'] tbody tr",
              )
              .count(),
            5,
          );
          await week
            .getByLabel("Overlap reuse assumption")
            .selectOption("main");
          const winner = replay.getByTestId("holdout-winner");
          await winner
            .getByText("Retain 30 seconds", { exact: true })
            .waitFor();
          await replay.getByRole("slider").press("Home");
          await winner.getByText("Retain 5 minutes", { exact: true }).waitFor();
          await replay.getByRole("slider").press("End");
          await winner
            .getByText("Evict immediately", { exact: true })
            .waitFor();
          await replay
            .getByText("15,852 of 32,161 calls", { exact: false })
            .waitFor();
          await replay.getByText("Inspect sampling and exclusions").click();
          await replay
            .getByRole("cell", { name: "4,477", exact: true })
            .waitFor();
          await replay
            .getByRole("heading", { name: "What partner data must establish" })
            .waitFor();
          await page
            .getByText("Lifecycle cost index", { exact: false })
            .first()
            .waitFor();
          await page
            .getByLabel("Candidate intervention")
            .selectOption({ label: "Compact context" });
          await page
            .getByRole("heading", { name: "Rerun matched coding tasks" })
            .waitFor();
          const cohort = page.getByRole("group", { name: "Incumbent policy" });
          for (const [field, value] of [
            ["Total attributable spend (USD)", "24"],
            ["Submitted tasks", "6"],
            ["Accepted tasks", "4"],
            ["Tasks finished by deadline", "4"],
            ["Accepted and on time", "3"],
            ["Tasks needing human intervention", "1"],
          ]) {
            await cohort.getByLabel(field, { exact: true }).fill(value);
          }
          await cohort
            .getByText("$8.00 per accepted, on-time task", { exact: true })
            .waitFor();
          await cohort.getByLabel("Accepted and on time").fill("0");
          await cohort
            .getByText("Check the counts.", { exact: false })
            .waitFor();
          await cohort.getByLabel("Accepted tasks", { exact: true }).fill("0");
          await cohort.getByText("Undefined cost", { exact: false }).waitFor();
        }
        if (path === "/lab") {
          await page.locator(".chart svg").first().waitFor();
          const before = await page.locator(".chart").innerHTML();
          await page
            .getByRole("slider", { name: "batch_M", exact: true })
            .press("Home");
          await page.getByText("Breakpoint tripped", { exact: true }).waitFor();
          assert.notEqual(await page.locator(".chart").innerHTML(), before);
          await page
            .getByRole("button", { name: "Reset to verified baseline" })
            .click();
          await page.locator(".alert").waitFor({ state: "hidden" });
          for (let i = 2; i <= 8; i++) {
            await page
              .getByRole("button", { name: "Lab 0" + i, exact: true })
              .click();
            await page.locator(".chart").waitFor();
            await page
              .getByRole("button", { name: "Trigger breakpoint preset" })
              .click();
            await page.locator(".alert").waitFor();
            await page.waitForLoadState("networkidle");
          }
        }
        if (path === "/learn") {
          for (const item of await page.locator("article").all()) {
            await item.getByRole("button").click();
            await item.getByText("NotebookLM kit", { exact: true }).click();
            assert.equal(
              await item.locator('a[href*="static-data/documents"]').count(),
              4,
            );
          }
        }
        assert.equal(
          await page.locator("html").getAttribute("data-theme"),
          colorScheme,
        );
        assert(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
          path + " overflows at " + width,
        );
        visits++;
      }
      await ctx.close();
    }
  // Simulate an HTML-only static host. Verify every offline scenario against the API.
  const page = await browser.newPage();
  page.on("pageerror", (err) => errors.push(err.message));
  await page.route("**/api/v1/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<!doctype html>" }),
  );
  await page.goto(origin + "/#/lab");
  for (let i = 1; i <= 8; i++) {
    await page.getByRole("button", { name: "Lab 0" + i, exact: true }).click();
    await page.locator(".chart svg").first().waitFor();
    const id = "lab0" + i;
    const live = await (
      await page.request.post(origin + "/api/v1/labs/" + id + "/simulate", {
        data: { params: {} },
      })
    ).json();
    for (const p of live.series) {
      const value = await page
        .locator(".chart svg")
        .nth(live.series.indexOf(p))
        .getAttribute("aria-label");
      assert(
        Math.abs(Number(value.split(" scenario ")[1]) - p.simulated) <
          1e-7 * Math.max(1, p.simulated),
        id + " " + p.metric,
      );
    }
    await page
      .getByRole("button", { name: "Trigger breakpoint preset" })
      .click();
    await page.locator(".alert").waitFor();
  }
  await page
    .getByRole("link", { name: "Coding-agent decisions", exact: true })
    .click();
  await page.getByText("Cross-plane what-if", { exact: true }).waitFor();
  await page.getByRole("table", { name: "Measured public task costs" }).waitFor();
  await page.getByRole("table", { name: "Five-day switch movement" }).waitFor();
  await page
    .getByTestId("holdout-winner")
    .getByText("Retain 30 seconds", { exact: true })
    .waitFor();
  await page.getByLabel("Step-verified harness").check();
  const expected = await (
    await page.request.post(origin + "/api/v1/vision/flywheel-calc", {
      data: { use_harness: true },
    })
  ).json();
  await page
    .getByText(
      expected.task_success_pct.toLocaleString("en-US", {
        maximumFractionDigits: 2,
      }),
      { exact: true },
    )
    .waitFor();
  assert.deepEqual(errors, []);
  console.log(
    visits +
      " live route/viewport/theme checks and 8 offline labs passed. Zero errors or overflow.",
  );
} finally {
  await browser.close();
}
