import { expect, test } from "@playwright/test";

test("guided demo introduces the question and leaves assumptions to the user", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Understand what changing a machine setting might do." })).toBeVisible();
  await expect(page.getByText("machine_load_setpoint")).toBeVisible();
  await expect(page.getByText("failure", { exact: false }).first()).toBeVisible();
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await expect(page.locator(".sidebar")).toHaveCount(0);
  await page.waitForTimeout(500);
  await page.screenshot({ path: "test-results/demo-welcome.png" });
  await expect(page.locator(".sample-reading-feature strong")).toHaveText("65.0 °C");
  await expect(page.locator(".sample-chart-line")).toHaveCSS("stroke-dashoffset", "0px");
  await page.locator(".sample-explorer").screenshot({ path: "test-results/demo-sample-explorer.png" });
  await page.getByRole("slider", { name: "Sample observation" }).press("ArrowRight");
  await expect(page.locator(".sample-reading-feature strong")).toHaveText("46.8 °C");
  for (const width of [1440, 1100, 700, 390]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What happens if we change a factory setpoint?" })).toBeVisible();
  await page.screenshot({ path: "test-results/demo-overview-after.png" });

  await page.getByRole("button", { name: "Load sample and investigate" }).click();
  await expect(page.getByRole("heading", { name: "Investigate" })).toBeVisible();
  await expect(page.getByLabel("Dataset")).not.toHaveValue("");
  await page.getByRole("button", { name: "Use example question" }).click();
  await expect(page.getByLabel("Treatment")).toHaveValue("coolant_setpoint");
  await expect(page.getByLabel("Outcome")).toHaveValue("temperature");
  await expect(page.getByLabel("Setpoints exogenous")).not.toBeChecked();
  await expect(page.getByLabel("Single regime confirmed")).not.toBeChecked();
  await expect(page.getByLabel("Temporal continuity confirmed")).not.toBeChecked();
  await page.screenshot({ path: "test-results/demo-investigate-after.png" });
});

test("landing animation stops with reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const flow = page.locator(".welcome-flow-dot").first();
  await expect(flow).toBeAttached();
  expect(await flow.evaluate((el) => getComputedStyle(el).animationName)).toBe("none");
  await expect(page.locator(".sample-chart-line")).toBeVisible();
  expect(await page.locator(".sample-chart-line").evaluate((el) => getComputedStyle(el).strokeDashoffset)).toBe("0px");
});
