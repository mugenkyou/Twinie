// Captures the README/docs screenshots from the real app. Skipped in normal runs:
//   TWINIE_SHOWCASE=1 npx playwright test e2e/showcase.spec.ts   (set TWINIE_SHOTS_DIR to choose the output folder)
import { expect, test, type Page } from "@playwright/test";

const OUT = process.env.TWINIE_SHOTS_DIR ?? "../../docs/screenshots";
const nav = (page: Page, name: string) => page.getByRole("navigation").getByRole("button", { name, exact: true }).click();

test.skip(!process.env.TWINIE_SHOWCASE, "screenshot capture only");
test.use({ viewport: { width: 1440, height: 900 } });
test.setTimeout(300_000);

test("capture the product walkthrough", async ({ page }) => {
  const shot = (name: string) => page.screenshot({ path: `${OUT}/${name}.png` });
  const panel = (title: string) => page.locator(`.panel:has(h2:text-is("${title}"))`).first();
  const panelShot = async (title: string, name: string) => {
    const el = panel(title); await el.scrollIntoViewIfNeeded(); await el.screenshot({ path: `${OUT}/${name}.png` });
  };

  await page.goto("/");
  await expect(page.locator(".sample-reading-feature strong")).toHaveText("65.0 °C");
  await expect(page.locator(".sample-chart-line")).toHaveCSS("stroke-dashoffset", "0px");
  await shot("00_welcome");
  await page.locator(".sample-explorer").scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await page.locator(".sample-explorer").screenshot({ path: `${OUT}/00_sample_explorer.png` });

  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await expect(page.getByRole("heading", { name: "Factory overview" })).toBeVisible();
  await expect(page.locator('[data-status="ok"]')).toBeVisible();
  await shot("10_demo_overview_after");

  await nav(page, "Telemetry");
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
  await page.getByRole("button", { name: "Assess quality" }).click();
  await expect(page.locator('.panel:has(h2:text("Data quality")) [data-status="PASS"]')).toBeVisible();
  await page.getByRole("button", { name: "Compare windows" }).click();
  await expect(page.getByTestId("regime-result")).toContainText("CHANGE DETECTED");
  await page.waitForTimeout(500);
  await shot("12_telemetry");
  await panelShot("Regime shift", "07_regime_evidence");
  await page.getByLabel("Window end").fill("5000");
  await page.getByLabel("Window label").fill("pre_shift");
  await page.getByRole("button", { name: "Create window dataset" }).click();
  await expect(page.locator(".sidebar-foot")).toContainText("pre_shift");

  await nav(page, "Data context");
  await expect(page.getByTestId("capabilities")).toBeVisible();
  await page.waitForTimeout(300);
  await shot("13_data_context");

  await nav(page, "Investigate");
  await page.getByRole("button", { name: "Use example question" }).click();
  await shot("11_demo_investigate_after");
  await page.getByLabel("Setpoints exogenous").check();
  await page.getByLabel("Single regime confirmed").check();
  await page.getByLabel("Temporal continuity confirmed").check();
  await shot("01_investigation_entry");
  await page.getByRole("button", { name: "Run investigation" }).click();
  await expect(page.getByTestId("routing-inspector")).toContainText("Why this configuration");
  await panelShot("Routing inspector", "03_routing_inspector");
  await page.getByLabel("Acknowledge setpoint exogeneity for this run").check();
  await page.getByRole("button", { name: "Accept recommendation and run" }).click();
  await expect(page.getByTestId("run-headline")).toContainText("identified and estimated", { timeout: 200_000 });
  await page.waitForTimeout(800);
  const studio = page.getByTestId("execution-studio").first();
  await studio.scrollIntoViewIfNeeded();
  await studio.getByTestId("exec-node-estimation").click();
  await studio.screenshot({ path: `${OUT}/02_execution_studio.png` });
  await panelShot("Conditional slope across operating windows", "06_diagnostics_slope");

  await nav(page, "Discovery");
  await page.waitForTimeout(400);
  await shot("14_discovery");

  await nav(page, "Causal graph");
  await page.waitForTimeout(800);
  await shot("04_causal_graph");

  await nav(page, "Intervention");
  await page.waitForTimeout(400);
  await shot("15_intervention");

  await nav(page, "Results");
  await page.waitForTimeout(600);
  await shot("05_identification_estimate");

  await nav(page, "History");
  await expect(page.getByTestId("history-table")).toBeVisible();
  await shot("16_history");
  await page.getByTestId("history-table").locator("tbody button").first().click();
  await expect(page.getByTestId("investigation-report")).toBeVisible();
  await page.waitForTimeout(800);
  await shot("09_investigation_report");

  await nav(page, "Causal memory");
  await expect(page.getByTestId("claims-table")).toBeVisible();
  await page.waitForTimeout(400);
  await shot("17_causal_memory");

  await nav(page, "Replay lab");
  await expect(page.getByTestId("metrics")).toBeVisible();
  await page.locator("label.field select").first().selectOption({ index: 1 });
  await page.getByRole("button", { name: "Run experiment" }).click();
  await expect(page.locator('[data-testid^="result-"]').first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(500);
  await panel("New experiment").evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(300);
  await shot("08_replay_lab");
});
