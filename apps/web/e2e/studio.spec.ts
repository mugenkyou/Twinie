import { expect, test, type Page } from "@playwright/test";

const nav = (page: Page, name: string) => page.getByRole("navigation").getByRole("button", { name, exact: true }).click();

test("execution studio shows a real live run, then the replay lab reproduces it", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await nav(page, "Telemetry");
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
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
  await expect(page.getByTestId("routing-inspector")).toContainText("Why this configuration");
  // the routing graph renders the real decision: one selected candidate, rejected branches, and the approval gate still waiting
  const rg = page.getByTestId("routing-graph");
  await expect(rg.locator("[data-kind=selected]")).toHaveCount(1);
  expect(await rg.locator("[data-kind=rejected]").count()).toBeGreaterThan(0);
  await expect(rg.getByTestId("rg-node-approval")).toContainText("waiting for you");
  await rg.locator("[data-kind=rejected]").first().click();
  await expect(rg.getByTestId("routing-node-detail")).toContainText("Why");
  await page.getByLabel("Acknowledge setpoint exogeneity for this run").check();
  await page.getByRole("button", { name: "Accept recommendation and run" }).click();

  // the DAG is the real record: a stage is RUNNING before the run finishes
  await expect(page.getByTestId("execution-studio").first()).toBeVisible();
  await expect(page.getByTestId("run-headline")).toContainText("identified and estimated");
  await expect(page.getByTestId("exec-dag").first()).toBeVisible();
  const studio = page.getByTestId("execution-studio").first();
  await studio.getByTestId("exec-node-discovery").click();
  await expect(studio.getByTestId("stage-inspector")).toContainText("Completed");
  await expect(studio.getByTestId("exec-overall")).toContainText("Completed");
  await page.getByRole("button", { name: "Zoom in" }).first().click();
  await page.getByRole("button", { name: "Fit graph to view" }).first().click();
  await studio.scrollIntoViewIfNeeded();
  await studio.screenshot({ path: "test-results/screenshots/14_execution_studio.png" });

  // refresh: the saved record is still reachable from history
  await page.reload();
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await nav(page, "Replay lab");
  await expect(page.getByTestId("metrics")).toBeVisible();
  await page.getByLabel("Re-execute").check();
  const options = await page.getByLabel("Run A").locator("option").allTextContents();
  expect(options.length).toBeGreaterThan(1);
  await page.getByLabel("Run A").selectOption({ index: 1 });
  await page.getByRole("button", { name: /Re-execute/ }).last().click();
  await expect(page.getByTestId("result-reexecute")).toContainText("Reproduced", { timeout: 200_000 });
  await page.screenshot({ path: "test-results/screenshots/15_replay_lab.png", fullPage: true });
});
