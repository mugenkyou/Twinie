import { expect, test } from "@playwright/test";

test("graph minimap stays a small inset, not a full-size overlay", async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 950 });
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await page.getByRole("navigation").getByRole("button", { name: "Telemetry", exact: true }).click();
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();
  await page.getByRole("navigation").getByRole("button", { name: "Discovery", exact: true }).click();
  await page.getByLabel("CI test").selectOption("fisherz_power");
  await page.getByRole("button", { name: "Run causal discovery" }).click();
  await page.getByRole("button", { name: "View graph →" }).click();
  const mini = page.getByLabel("Graph minimap");
  await expect(mini).toBeVisible();
  expect((await mini.boundingBox())!.width).toBeLessThan(200);
});
