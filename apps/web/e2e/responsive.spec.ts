import { expect, test } from "@playwright/test";

const PAGES = ["Overview", "Investigate", "Telemetry", "Discovery", "Causal graph", "Intervention", "Results", "History", "Causal memory"];
const SIZES = [["desktop", 1440, 900], ["tablet", 820, 1180], ["mobile", 390, 844]] as const;

test("every page stays inside the viewport at desktop, tablet and mobile, with and without data", async ({ page }) => {
  await page.goto("/");
  for (const loaded of [false, true]) {
    if (loaded) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.getByRole("navigation").getByRole("button", { name: "Telemetry", exact: true }).click();
      await page.getByRole("button", { name: "Load simulator telemetry" }).click();
      await expect(page.getByTestId("preview-table")).toBeVisible();
      await page.getByRole("button", { name: "Compare windows" }).click();
      await expect(page.getByTestId("regime-result")).toContainText("CHANGE DETECTED");
    }
    for (const [size, width, height] of SIZES) {
      await page.setViewportSize({ width, height });
      for (const name of PAGES) {
        if (width <= 900) await page.getByRole("button", { name: "Open navigation" }).click();
        await page.getByRole("navigation").getByRole("button", { name, exact: true }).click();
        await page.waitForTimeout(150);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `${name} @ ${size} (${loaded ? "data" : "empty"}) overflows by ${overflow}px`).toBeLessThanOrEqual(0);
        if (loaded && (name === "Telemetry" || name === "Overview")) await page.screenshot({ path: `test-results/screenshots/r_${name}_${size}.png`, fullPage: true });
      }
    }
  }
});
