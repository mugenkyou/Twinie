import { expect, test } from "@playwright/test";

test("sample data loads in one click and yields the directed graph", async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 950 });
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await page.getByRole("navigation").getByRole("button", { name: "Telemetry", exact: true }).click();
  await page.getByRole("button", { name: "Load sample data" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
  await page.getByRole("navigation").getByRole("button", { name: "Discovery", exact: true }).click();
  await page.getByRole("button", { name: "Use the sample-data preset" }).click();
  await page.getByLabel("Acknowledge setpoint exogeneity").check();
  await page.getByRole("button", { name: "Run causal discovery" }).click();
  await page.getByRole("button", { name: "View graph →" }).click();
  await expect(page.getByTestId("pag-edge")).toHaveCount(18);
  await expect(page.locator('[data-testid="pag-edge"][data-class="definite"]')).toHaveCount(7);
});

test("the graph updates when discovery is re-run with different settings", async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 950 });
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  const nav = (n: string) => page.getByRole("navigation").getByRole("button", { name: n, exact: true }).click();
  await nav("Telemetry");
  await page.getByRole("button", { name: "Load sample data" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
  await nav("Discovery");
  await page.getByRole("button", { name: "Use the sample-data preset" }).click();
  await page.getByLabel("Acknowledge setpoint exogeneity").check();
  await page.getByRole("button", { name: "Run causal discovery" }).click();
  await page.getByRole("button", { name: "View graph →" }).click();
  await expect(page.locator('[data-testid="pag-edge"][data-class="definite"]')).toHaveCount(7);
  await nav("Discovery");
  await page.getByLabel("Enforce setpoint tiers").uncheck();
  await page.getByRole("button", { name: "Run causal discovery" }).click();
  await page.getByRole("button", { name: "View graph →" }).click();
  await expect(page.locator('[data-testid="pag-edge"][data-class="definite"]')).toHaveCount(0);
});
