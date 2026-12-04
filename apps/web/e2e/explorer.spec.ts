import { expect, test } from "@playwright/test";

test("telemetry chart: select rows, zoom, reset and hand the range to the window form", async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 950 });
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await page.getByRole("navigation").getByRole("button", { name: "Telemetry", exact: true }).click();
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  const chart = page.getByTestId("timeseries").first();
  await expect(chart).toBeVisible();
  await chart.scrollIntoViewIfNeeded();
  const box = (await chart.locator("svg").boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.6, box.y + box.height * 0.5, { steps: 8 });
  await page.mouse.up();
  await expect(page.getByTestId("brush-bar")).toContainText("Selected rows");
  await page.getByRole("button", { name: "Use as window" }).click();
  const start = Number(await page.getByLabel("Window start").inputValue());
  const end = Number(await page.getByLabel("Window end").inputValue());
  expect(end).toBeGreaterThan(start);
  expect(start).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Zoom in temperature" }).click();
  await page.getByRole("button", { name: "Reset zoom" }).click();
  await page.screenshot({ path: "test-results/screenshots/12_explorer.png", fullPage: true });
});

test("a browser refresh keeps the API's datasets selectable", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await page.getByRole("navigation").getByRole("button", { name: "Telemetry", exact: true }).click();
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await page.getByRole("navigation").getByRole("button", { name: "Telemetry", exact: true }).click();
  await expect(page.getByText("simulator seed=42").first()).toBeVisible();
});
