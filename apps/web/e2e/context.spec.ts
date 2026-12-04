import { expect, test, type Page } from "@playwright/test";

const nav = (page: Page, name: string) => page.getByRole("navigation").getByRole("button", { name, exact: true }).click();

const COLS = ["machine_load_setpoint", "machine_load", "coolant_setpoint", "coolant_flow", "temperature", "vibration", "pressure", "failure"];
const SPEC = {
  name: "plant A",
  variables: COLS.map((id) => ({
    id, description: `${id} sensor`, unit: "x",
    roles: id === "coolant_setpoint" ? ["observed", "controllable"] : id === "temperature" ? ["observed", "outcome"] : ["observed"],
    ...(id === "failure" ? { dtype: "binary" } : {}),
    ...(id === "coolant_setpoint" ? { minimum: -1e6, maximum: 1e6 } : {}),
  })),
  time: { start: "2026-01-01T00:00:00", timezone: "UTC", cadence_seconds: 60 },
};

test("data context: declare a dataset, add events, and see what Twinie can and cannot do", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Enter analysis portal" }).first().click();
  await nav(page, "Telemetry");
  await page.getByRole("button", { name: "Load simulator telemetry" }).click();
  await expect(page.getByTestId("preview-table")).toBeVisible();

  await nav(page, "Data context");
  await expect(page.getByTestId("capabilities")).toBeVisible();  // fresh data says "no dataset specification"; a reused data dir already has one
  await page.getByLabel("Specification (JSON)").fill(JSON.stringify(SPEC));
  await page.getByRole("button", { name: "Save specification" }).click();
  await expect(page.getByText(/^version \d+$/)).toBeVisible();
  await expect(page.getByTestId("capabilities")).toContainText("event alignment");

  await page.getByLabel("Source").fill("maintenance export");
  await page.getByLabel(/Events \(JSON list/).fill(JSON.stringify([
    { timestamp: "2026-01-01T01:00:00", kind: "maintenance", note: "filter swap" },
    { timestamp: "not a time", kind: "alarm" },
  ]));
  await page.getByRole("button", { name: "Save events" }).click();
  await expect(page.getByTestId("event-sets")).toContainText("maintenance export");
});
