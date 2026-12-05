import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, resolveApiBase } from "./client";

afterEach(() => vi.unstubAllGlobals());
const respond = (status: number, body: unknown) => vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status })));

describe("api client", () => {
  it("posts typed JSON to the proxied API path", async () => {
    const f = respond(200, { estimate_id: "est_1" });
    vi.stubGlobal("fetch", f);
    await api.estimate({ dataset_id: "d", report_id: "r", model_id: "m", identification_id: "i", target_value: 26.1,
      baseline_value: null, single_regime_confirmed: false, temporal_continuity_confirmed: false });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/estimates");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body)).target_value).toBe(26.1);
  });

  it("surfaces the backend's error detail", async () => {
    vi.stubGlobal("fetch", respond(400, { detail: "Invalid discovery configuration: Unsupported algorithm/ci_test combination" }));
    await expect(api.reports()).rejects.toMatchObject({ status: 400, message: expect.stringContaining("combination") });
  });

  it("joins FastAPI validation errors", async () => {
    vi.stubGlobal("fetch", respond(422, { detail: [{ msg: "set acknowledge_setpoint_exogeneity=true" }, { msg: "bad" }] }));
    await expect(api.health()).rejects.toThrow("set acknowledge_setpoint_exogeneity=true; bad");
  });

  it("reports an unreachable API clearly", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("fetch failed"))));
    const err = await api.health().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toMatch(/Cannot reach the Twinie API/);
  });

  it("uploads CSV as multipart form data", async () => {
    const f = respond(200, {});
    vi.stubGlobal("fetch", f);
    await api.uploadCsv(new File(["temperature\n1\n"], "t.csv", { type: "text/csv" }));
    const [, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(init.body).toBeInstanceOf(FormData);
  });

  it("resolves API base URL for local proxy and deployed origins", () => {
    expect(resolveApiBase(undefined)).toBe("/api");
    expect(resolveApiBase("")).toBe("/api");
    expect(resolveApiBase("https://twinie-api.onrender.com")).toBe("https://twinie-api.onrender.com/api");
    expect(resolveApiBase("https://twinie-api.onrender.com/")).toBe("https://twinie-api.onrender.com/api");
    expect(resolveApiBase("https://twinie-api.onrender.com/api")).toBe("https://twinie-api.onrender.com/api");
    expect(resolveApiBase("https://twinie-api.onrender.com/api/")).toBe("https://twinie-api.onrender.com/api");
  });
});
