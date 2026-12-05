import { expect, test, type Page } from "@playwright/test";

const SHOTS = "test-results/screenshots"; // ignored by git (test-results/)
const nav = (page: Page, name: string) => page.getByRole("navigation").getByRole("button", { name, exact: true }).click();
const fmt4 = (x: number) => x.toFixed(4);

test("full investigation: telemetry → discovery → PAG → identification → estimate → save → reopen, plus an abstention", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await expect(page.getByRole("heading", { name: "Factory overview" })).toBeVisible();
  await expect(page.locator('[data-status="ok"]')).toBeVisible();

  // 1. Telemetry
  await nav(page, "Telemetry");
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
  await page.getByRole("button", { name: "Assess quality" }).click();
  await expect(page.locator('.panel:has(h2:text("Data quality")) [data-status="PASS"]')).toBeVisible();
  await page.getByRole("button", { name: "Compare windows" }).click();
  await expect(page.getByTestId("regime-result")).toContainText("CHANGE DETECTED");
  await page.screenshot({ path: `${SHOTS}/02_telemetry.png`, fullPage: true });

  await page.getByLabel("Window end").fill("5000");
  await page.getByLabel("Window label").fill("pre_shift");
  await page.getByRole("button", { name: "Create window dataset" }).click();
  await expect(page.locator(".sidebar-foot")).toContainText("pre_shift");
  await page.getByRole("button", { name: "Assess quality" }).click();
  await expect(page.locator('.panel:has(h2:text("Data quality")) [data-status="PASS"]')).toBeVisible();

  // 2. Discovery: routing recommendation, explicit exogeneity opt-in
  await nav(page, "Discovery");
  await expect(page.getByLabel("CI test")).toHaveValue("kci"); // engine default, nothing pre-enabled
  await expect(page.getByLabel("Enforce setpoint tiers")).not.toBeChecked();
  await page.getByLabel("Setpoints exogenous for routing").check();
  await page.getByRole("button", { name: "Get recommendation" }).click();
  await expect(page.getByTestId("route-decision")).toContainText("fisherz_power");
  await expect(page.getByTestId("route-decision")).toContainText("adaptive: true");
  await expect(page.getByTestId("route-decision")).toContainText("Sufficiently supported"); // simulator window inside one checked regime
  await expect(page.getByTestId("route-candidates")).toContainText("PC assumes causal sufficiency");
  await page.getByRole("button", { name: /Accept and apply/ }).click();
  await expect(page.getByRole("button", { name: "Accepted and applied to form" })).toBeVisible();
  await expect(page.getByLabel("CI test")).toHaveValue("fisherz_power");
  const run = page.getByRole("button", { name: "Run causal discovery" });
  await expect(run).toHaveAttribute("aria-disabled", "true"); // blocked until acknowledged
  await page.getByLabel("Acknowledge setpoint exogeneity").check();
  await page.screenshot({ path: `${SHOTS}/03_discovery_config.png`, fullPage: true });
  const discResp = page.waitForResponse((r) => r.url().endsWith("/api/discovery"));
  await run.click();
  const disc = await (await discResp).json();
  expect(disc.config.ci_test).toBe("fisherz_power");
  expect(disc.config.enforce_setpoint_tiers).toBe(true);
  await expect(page.getByTestId("routing-history")).toContainText("SUCCESS"); // the run's outcome is recorded on the accepted decision
  await page.getByRole("button", { name: "View graph →" }).click();

  // 3. PAG: rendered edges are exactly the engine's edges, circle marks never drawn as arrows
  await expect(page.getByTestId("exogeneity-banner")).toBeVisible();
  const edges = page.getByTestId("pag-edge");
  await expect(edges).toHaveCount(disc.report.edges.length);
  for (const e of disc.report.edges) {
    const g = page.locator(`[data-testid="pag-edge"][data-notation="${e.notation}"]`);
    const marks = [e.source_endpoint, e.target_endpoint];
    await expect(g.locator('[data-mark="CIRCLE"]')).toHaveCount(marks.filter((m: string) => m === "CIRCLE").length);
    await expect(g.locator('[data-mark="ARROW"]')).toHaveCount(marks.filter((m: string) => m === "ARROW").length);
  }
  await page.getByTestId("edge-table").getByText("coolant_flow o-> temperature").click();
  await expect(page.getByTestId("edge-detail")).toContainText("uncertain orientation");
  await page.screenshot({ path: `${SHOTS}/04_causal_graph.png`, fullPage: true });

  // 4. Identified effect → estimate
  await page.getByRole("button", { name: "Analyse an intervention →" }).click();
  await page.getByLabel("Treatment").selectOption("coolant_setpoint");
  await page.getByLabel("Outcome").selectOption("temperature");
  await page.getByRole("button", { name: "Run identification" }).click();
  await expect(page.getByTestId("identification-view").locator('[data-status="IDENTIFIED"]')).toBeVisible();
  await page.getByLabel("Target value").fill("26.1");
  await page.getByLabel("Baseline value").fill("22.5");
  await page.getByLabel("Single regime confirmed").check();
  await page.getByLabel("Temporal continuity confirmed").check();
  await page.screenshot({ path: `${SHOTS}/05_intervention.png`, fullPage: true });
  const estResp = page.waitForResponse((r) => r.url().endsWith("/api/estimates"));
  await page.getByRole("button", { name: "Estimate causal effect" }).click();
  const est = (await (await estResp).json()).estimate;
  expect(est.status).toBe("ESTIMATED");
  // The UI shows the backend's number, formatted, not its own computation.
  await expect(page.getByTestId("effect-value")).toHaveText(fmt4(est.estimated_effect));
  await expect(page.getByTestId("ci")).toHaveText(`[${fmt4(est.ci_lower)}, ${fmt4(est.ci_upper)}]`);
  await expect(page.getByTestId("exogeneity-banner").first()).toBeVisible();
  await page.getByLabel("Investigation title").fill("E2E: coolant setpoint → temperature");
  const savedEstimate = page.waitForResponse((r) => r.url().endsWith("/api/investigations") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Save investigation" }).click();
  const savedEstimateId = (await (await savedEstimate).json()).investigation_id;
  await expect(page.getByText(/Saved as inv_/)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/06_results_estimated.png`, fullPage: true });

  // 5. Unsupported effect: the correlation-trap pair abstains at identification
  await nav(page, "Intervention");
  await page.getByLabel("Treatment").selectOption("temperature");
  await page.getByLabel("Outcome").selectOption("failure");
  await page.getByRole("button", { name: "Run identification" }).click();
  await expect(page.getByText("Not identified: Twinie will not estimate this effect")).toBeVisible();
  await expect(page.getByRole("button", { name: "Estimate causal effect" })).toHaveAttribute("aria-disabled", "true");
  await nav(page, "Results");
  await expect(page.getByTestId("identification-abstention")).toBeVisible();
  await expect(page.getByTestId("effect-value")).toHaveCount(0);
  await page.getByLabel("Investigation title").fill("E2E: temperature → failure (abstains)");
  await page.getByRole("button", { name: "Save investigation" }).click();
  await expect(page.getByText(/Saved as inv_/)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/07_results_abstention.png`, fullPage: true });

  // 6. History: reopen the saved estimate report
  await nav(page, "History");
  await page.getByRole("searchbox", { name: "Search investigations" }).fill(savedEstimateId);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByTestId("history-table").locator("tbody tr")).toHaveCount(1);
  await expect(page.getByTestId("history-table")).toContainText("SIMULATOR ONLY");
  await page.getByTestId("history-table").getByText("E2E: coolant setpoint → temperature").first().click();
  await expect(page.getByTestId("investigation-report")).toBeVisible();
  await expect(page.getByTestId("effect-value")).toHaveText(fmt4(est.estimated_effect));
  await expect(page.getByTestId("exogeneity-banner").first()).toBeVisible();
  await expect(page.getByTestId("saved-record-banner")).toContainText("not a live analysis");
  await expect(page.getByTestId("integrity")).toHaveText("ok");
  await page.screenshot({ path: `${SHOTS}/08_history_report.png`, fullPage: true });

  // 6b. Causal memory: both saved findings became claims; the abstention stays unidentified
  await nav(page, "Causal memory");
  const claims = page.getByTestId("claims-table");
  await expect(claims.locator("tr", { hasText: "coolant_setpoint → temperature" }).locator('[data-status="supported"]')).toBeVisible();
  await expect(claims.locator("tr", { hasText: "temperature → failure" }).locator('[data-status="unidentified"]')).toBeVisible();
  await claims.getByText("coolant_setpoint → temperature").click();
  await expect(page.getByTestId("claim-history")).toContainText("supported");
  await page.screenshot({ path: `${SHOTS}/10_causal_memory.png`, fullPage: true });
  await nav(page, "History");
  await page.getByTestId("history-table").getByText("E2E: coolant setpoint → temperature").first().click();

  // 7. Responsive: the saved report and the graph stay usable without page-level horizontal overflow
  for (const [name, width, height] of [["wide", 1600, 900], ["desktop", 1366, 768]] as const) {
    await page.setViewportSize({ width, height });
    await expect(page.getByTestId("investigation-report")).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `${name}: page scrolls horizontally by ${overflow}px`).toBeLessThanOrEqual(0);
    await expect(page.getByTestId("pag-edge")).toHaveCount(disc.report.edges.length);
    await page.screenshot({ path: `${SHOTS}/09_responsive_${name}_report.png`, fullPage: true });
  }
  await page.setViewportSize({ width: 1440, height: 900 });

  await nav(page, "Overview");
  await expect(page.locator('.panel:has(h2:text("Latest causal analysis"))')).toContainText("fisherz_power");
  await page.screenshot({ path: `${SHOTS}/01_overview.png`, fullPage: true });
});

test("invalid CSV upload shows the backend's validation message", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await nav(page, "Telemetry");
  await page.getByLabel("CSV file").setInputFiles({ name: "bad.csv", mimeType: "text/csv", buffer: Buffer.from("temperature,internal_stress\n1,2\n") });
  await page.getByRole("button", { name: "Upload CSV" }).click();
  await expect(page.getByRole("alert")).toContainText("non-observable or unsupported columns");
  await page.getByLabel("CSV file").setInputFiles({ name: "ok.csv", mimeType: "text/csv", buffer: Buffer.from("temperature,failure\n50,0\n51,\n52,1\n") });
  await page.getByRole("button", { name: "Upload CSV" }).click();
  await expect(page.getByTestId("preview-table")).toContainText("NaN");
});

test("unified investigation: one question through every stage, with explicit acceptance", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await nav(page, "Telemetry");
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
  await page.getByRole("button", { name: "Compare windows" }).click();
  await expect(page.getByTestId("regime-result")).toContainText("CHANGE DETECTED");
  await page.getByLabel("Window end").fill("5000");
  await page.getByLabel("Window label").fill("pre_shift");
  await page.getByRole("button", { name: "Create window dataset" }).click();
  await expect(page.locator(".sidebar-foot")).toContainText("pre_shift");

  await nav(page, "Investigate");
  await page.getByLabel("Treatment").selectOption("coolant_setpoint");
  await page.getByLabel("Outcome").selectOption("temperature");
  await page.getByLabel("Setpoints exogenous").check();
  await page.getByLabel("Single regime confirmed").check();
  await page.getByLabel("Temporal continuity confirmed").check();
  await page.getByRole("button", { name: "Run investigation" }).click();
  await expect(page.getByTestId("run-headline")).toContainText("accept routing decision");
  await expect(page.locator('[data-stage="discovery"] [data-status="waiting"]')).toBeVisible(); // nothing ran yet

  const accept = page.getByRole("button", { name: "Accept recommendation and run" });
  await expect(accept).toHaveAttribute("aria-disabled", "true"); // tiers need the acknowledgement
  await page.getByLabel("Acknowledge setpoint exogeneity for this run").check();
  const resp = page.waitForResponse((r) => r.url().endsWith("/api/executions/start") && r.request().method() === "POST");
  await accept.click();
  const { run_id } = await (await resp).json();
  await expect(page.getByTestId("execution-studio").first()).toBeVisible(); // live progress while it runs
  await expect(page.getByTestId("run-headline")).toContainText("identified and estimated");
  const run = await (await page.request.get(`/api/investigate/runs/${run_id}`)).json();
  expect(run.status).toBe("completed");
  expect(run.execution.overall_status).toBe("COMPLETED");
  expect(run.setpoint_exogeneity_assumed).toBe(true);
  await expect(page.getByTestId("run-headline")).toContainText("identified and estimated");
  await expect(page.getByTestId("ci")).toContainText(fmt4(run.estimate.estimate.ci_lower));
  await expect(page.getByTestId("pag-edge")).toHaveCount(run.discovery.report.edges.length);
  await expect(page.getByTestId("slope-diagnostic")).toContainText("not proof");
  await expect(page.getByTestId("exogeneity-banner")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/11_unified_investigation.png`, fullPage: true });
});
