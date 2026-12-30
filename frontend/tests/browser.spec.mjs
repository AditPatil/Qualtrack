import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";
import { expect as playwrightExpect } from "playwright/test";
import * as XLSX from "xlsx";

const baseURL = process.env.QUALTRACK_TEST_URL;
const artifacts = process.env.QUALTRACK_TEST_ARTIFACTS;
const fixtures = process.env.QUALTRACK_TEST_FIXTURES;
const api = "/api/qualtrack";
const expect = playwrightExpect.configure({ timeout: 15000 });
let browser;

before(async () => {
  browser = await chromium.launch({
    channel: process.env.QUALTRACK_TEST_BROWSER || (process.platform === "win32" ? "msedge" : "chromium"),
    headless: true, args: ["--enable-unsafe-swiftshader"],
  });
});
after(async () => { await browser?.close(); });

async function workflow(name, run) {
  const context = await browser.newContext({ baseURL, viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
  await context.tracing.start({ screenshots: true, snapshots: true, sources: true });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  await page.coverage.startJSCoverage({ resetOnNavigation: false });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  try {
    await run(page);
    assert.deepEqual(errors, [], "Uncaught browser exceptions");
  } catch (error) {
    await page.screenshot({ path: join(artifacts, name + ".png"), fullPage: true }).catch(() => {});
    throw error;
  } finally {
    try {
      const coverage = await page.coverage.stopJSCoverage();
      const assets = coverage.filter(entry => entry.url.startsWith(baseURL + "/assets/")).map(entry => ({
        asset: entry.url.slice(baseURL.length),
        characters: entry.source?.length ?? null,
        functions: entry.functions,
      }));
      await writeFile(join(artifacts, name + "-bundle-coverage.json"), JSON.stringify(assets, null, 2));
    } finally {
      try {
        await context.tracing.stop({ path: join(artifacts, name + ".zip") });
      } finally {
        await context.close();
      }
    }
  }
}

async function download(page, label, file) {
  const [result] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: label, exact: true }).click()]);
  const path = join(artifacts, file);
  await result.saveAs(path);
  const data = await readFile(path);
  assert.ok(data.length > 0);
  return data;
}

test("employee workflow from Excel intake to shop work, one-pager and insights", async () => {
  await workflow("employee-workflow", async page => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "QualTrack", exact: true })).toBeVisible();
    await expect(page.locator(".qualtrack-home-shops li")).toHaveCount(6);
    await page.locator('a[href="/qualtrack/quality"]').click();
    await expect(page.getByRole("heading", { name: "Quality", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Upload Excel" }).click();
    const excel = await readFile(join(fixtures, "tracker.xlsx"));
    const upload = page.getByLabel("Complaint tracker (.xlsx)");
    const mimeType = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    await upload.setInputFiles({ name: "fixture.xlsx", mimeType, buffer: excel });
    await page.getByRole("button", { name: "Upload", exact: true }).click();
    await expect(page.getByText("Imported 6", { exact: false })).toBeVisible();
    await expect(page.locator(".qualtrack-issue-card")).toHaveCount(6);
    await upload.setInputFiles({ name: "duplicate.xlsx", mimeType, buffer: excel });
    await page.getByRole("button", { name: "Upload", exact: true }).click();
    await expect(page.getByText("Unchanged 6", { exact: false })).toBeVisible();
    await page.getByRole("button", { name: "Import history" }).click();
    await expect(page.getByText("duplicate.xlsx", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "New issue" }).click();
    const manual = page.locator(".qualtrack-manual-issue");
    await manual.getByLabel("Assigned shop").selectOption("nexon");
    await manual.getByLabel("Vehicle model").fill("Nexon");
    await manual.getByLabel("Component / aggregate").fill("Battery");
    await manual.getByLabel("Issue type").selectOption("safety");
    await manual.getByLabel("Escalation date").fill("2026-04-16");
    await manual.getByLabel("Issue description").fill("Browser manual battery complaint");
    await manual.getByRole("button", { name: "Create issue" }).click();
    await expect(page.getByText("Browser manual battery complaint", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Show filters" }).click();
    await page.getByPlaceholder("Complaint, component or VIN").fill("Browser manual battery complaint");
    await page.getByRole("button", { name: "Apply filters" }).click();
    await expect(page.locator(".qualtrack-issue-card")).toHaveCount(1);
    await page.getByRole("button", { name: "Clear filters" }).click();
    await expect(page.locator(".qualtrack-issue-card")).toHaveCount(7);
    await page.getByRole("button", { name: "Hide filters" }).click();
    const register = XLSX.read(await download(page, "Export Excel", "complaint-register.xlsx"));
    assert.equal(XLSX.utils.sheet_to_json(register.Sheets[register.SheetNames[0]], { header: 1 }).length, 8);

    await page.locator('a[href="/qualtrack/quality/nexon"]').first().click();
    const card = page.locator(".qualtrack-issue-card").filter({ hasText: "Browser manual battery complaint" });
    await card.getByRole("button", { name: /View issue/ }).click();
    const dialog = page.locator("dialog.qualtrack-issue-dialog");
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Add / update shop work" }).click();
    await dialog.getByLabel("Recorded by (optional)").fill("Test technician");
    await dialog.getByLabel("Root cause", { exact: true }).fill("Loose test connector");
    await dialog.getByLabel("Add before/after photos").setInputFiles(join(fixtures, "evidence.png"));
    await dialog.getByLabel("Description", { exact: true }).fill("Connector after test repair");
    await dialog.getByRole("button", { name: "Save shop work" }).click();
    await expect(dialog.getByText("Shop work saved.", { exact: false })).toBeVisible();
    await dialog.locator("fieldset.qualtrack-edit select").selectOption("completed");
    await dialog.getByRole("button", { name: "Save status" }).click();
    await expect(card.getByText("Completed", { exact: true })).toBeVisible();
    await card.getByRole("button", { name: /View issue/ }).click();
    await dialog.getByRole("button", { name: "View history" }).click();
    await expect(dialog.getByText(/Open.*Completed/)).toBeVisible();
    await dialog.getByRole("link", { name: "Open one-pager" }).click();
    await expect(page.getByRole("textbox", { name: "Root cause", exact: true })).toHaveValue("Loose test connector");
    await page.getByRole("textbox", { name: "Other remarks", exact: true }).fill("Browser verified the saved draft");
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(page.getByText("Draft saved.", { exact: true })).toBeVisible();
    await page.getByLabel("Upload complaint photo").setInputFiles({ name: "complaint.png", mimeType: "image/png", buffer: await readFile(join(fixtures, "evidence.png")) });
    await expect(page.getByAltText("complaint.png", { exact: true })).toBeVisible();
    const report = XLSX.read(await download(page, "Export Excel", "one-pager.xlsx"));
    assert.ok(report.SheetNames.includes("One-pager"));
    const slides = await download(page, "Export PowerPoint", "one-pager.pptx");
    assert.equal(slides.subarray(0, 2).toString(), "PK");
    await page.reload();
    await expect(page.getByRole("textbox", { name: "Other remarks", exact: true })).toHaveValue("Browser verified the saved draft");
    await expect(page.getByAltText("complaint.png", { exact: true })).toBeVisible();

    await page.goto("/qualtrack/insights");
    await expect(page.getByRole("heading", { name: "Insights Dashboard" })).toBeVisible();
    const total = page.getByRole("button", { name: /Total complaints/ });
    await expect(total).toContainText("7");
    await total.click();
    await expect(page.locator(".insights-details")).toContainText("7 complaints");
    for (const shop of ["punch_altroz", "harrier_safari", "nexon", "curvv", "tiago_tigor", "sierra"]) {
      await page.goto("/qualtrack/shops/" + shop);
      await expect(page.locator(".qualtrack-issue-card").first()).toBeVisible();
    }
  });
});

test("shop-scoped chat and narrow-screen navigation", async () => {
  await workflow("chat-and-mobile", async page => {
    const created = await page.request.post(api + "/complaints", { data: { request_id: randomUUID(), shop: "sierra", model: "Sierra", complaint: "Chat evaluation fixture", escalation_date: "2026-04-17" } });
    assert.equal(created.status(), 201, await created.text());
    const { total } = await (await page.request.get(api + "/insights?shop=sierra")).json();
    await page.goto("/qualtrack/shops/sierra");
    await page.getByRole("button", { name: "Ask QualTrack", exact: true }).click();
    await page.getByPlaceholder("Ask about complaints or attached documents").fill("How many complaints does this shop have?");
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith(api + "/chat") && r.request().method() === "POST"),
      page.getByRole("button", { name: "Send", exact: true }).click(),
    ]);
    const answer = await response.json();
    assert.equal(answer.total, total);
    assert.equal(answer.filters.shop, "sierra");
    await expect(page.locator(".insights-chat-turns")).toContainText("How many complaints does this shop have?");
    await page.getByRole("button", { name: "Full screen", exact: true }).click();
    await expect(page.getByRole("dialog", { name: "Ask QualTrack" })).toBeVisible();
    await page.getByRole("button", { name: "Exit full screen" }).click();
    await page.getByRole("button", { name: "Minimize" }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/qualtrack");
    await expect(page.getByRole("heading", { name: "QualTrack", exact: true })).toBeVisible();
    await page.locator('a[href="/qualtrack/quality"]').click();
    await expect(page.getByRole("heading", { name: "Quality", exact: true })).toBeVisible();
  });
});

test("vehicle model renders and a photo-view defect mark survives reopening", async () => {
  await workflow("vehicle-inspection", async page => {
    const created = await page.request.post(api + "/complaints", { data: { request_id: randomUUID(), shop: "punch_altroz", model: "Punch", complaint: "Inspection evaluation fixture", escalation_date: "2026-04-17" } });
    assert.equal(created.status(), 201);
    const { id } = await created.json();
    await page.goto("/qualtrack/shops/punch_altroz");
    const card = page.locator(".qualtrack-issue-card").filter({ hasText: "Inspection evaluation fixture" });
    await card.getByRole("button", { name: /View issue/ }).click();
    await page.getByRole("button", { name: /Open 3D model/ }).click();
    const viewer = page.locator("dialog.inspection-position-dialog");
    await expect(viewer.getByRole("button", { name: "Mark", exact: true })).toBeVisible({ timeout: 30000 });
    await expect(viewer.locator("canvas")).toBeVisible();
    await viewer.getByRole("button", { name: "Use photo views" }).click();
    await viewer.getByRole("button", { name: "Front", exact: true }).click();
    const photo = viewer.getByRole("button", { name: /Tata Punch front view/i });
    await expect(photo).toBeVisible();
    await photo.click();
    await viewer.getByRole("button", { name: "Use marked image" }).click();
    const position = page.getByRole("region", { name: "Vehicle and defect location" });
    await position.getByRole("button", { name: "Save", exact: true }).click();
    await expect(position.getByText("Vehicle position saved.")).toBeVisible();
    await page.locator("dialog.qualtrack-issue-dialog").getByRole("button", { name: "Close", exact: true }).click();
    await card.getByRole("button", { name: /View issue/ }).click();
    await expect(position.getByText("Front view marked", { exact: true })).toBeVisible();
    const saved = await (await page.request.get(api + `/complaints/${id}/vehicle-position`)).json();
    assert.equal(saved.defect_position.side, "front");
    assert.ok(saved.marked_image_url);
  });
});

test("concurrent API read load with 600+ complaint records", async () => {
  const form = new FormData();
  form.append("file", new Blob([await readFile(join(fixtures, "load.xlsx"))]), "load.xlsx");
  const uploaded = await fetch(baseURL + api + "/complaints/import", { method: "POST", body: form });
  assert.equal(uploaded.status, 201, await uploaded.text());
  const { total } = await (await fetch(baseURL + api + "/complaints")).json();
  assert.ok(total >= 600);
  const paths = ["/complaints", "/insights", "/insights/report", "/tasks?shop=nexon"];
  const timings = [];
  const started = performance.now();
  await Promise.all(Array.from({ length: 8 }, async (_, worker) => {
    for (let index = worker; index < 60; index += 8) {
      const path = paths[index % paths.length];
      const start = performance.now();
      const response = await fetch(baseURL + api + path, { signal: AbortSignal.timeout(30000) });
      assert.equal(response.status, 200);
      const result = await response.json();
      if (path === "/complaints" || path === "/insights") assert.equal(result.total, total);
      timings.push(performance.now() - start);
    }
  }));
  const elapsed = (performance.now() - started) / 1000;
  timings.sort((a, b) => a - b);
  const metrics = `Records: ${total}; requests: 60; clients: 8; throughput: ${(60 / elapsed).toFixed(1)} req/s; median: ${((timings[29] + timings[30]) / 2).toFixed(1)} ms; p95: ${timings[56].toFixed(1)} ms; max: ${timings[59].toFixed(1)} ms`;
  console.log(metrics);
  await writeFile(join(artifacts, "load-metrics.txt"), metrics + "\n");
});
