import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SessionProvider, pageFromPath, pathFromPage, useSession } from "./state";

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

function Probe() {
  const { page, go } = useSession();
  return (
    <div>
      <span data-testid="active-page">{page}</span>
      <button onClick={() => go("investigate")}>Go investigate</button>
    </div>
  );
}

describe("URL routing state", () => {
  it("maps valid and unknown paths cleanly", () => {
    expect(pageFromPath("/")).toBe("welcome");
    expect(pageFromPath("/investigate")).toBe("investigate");
    expect(pageFromPath("/history/")).toBe("history");
    expect(pageFromPath("/does-not-exist")).toBe("welcome");
    expect(pathFromPage("welcome")).toBe("/");
    expect(pathFromPage("overview")).toBe("/overview");
  });

  it("restores page from URL on load and updates history on navigation", () => {
    window.history.replaceState(null, "", "/history");
    render(<SessionProvider syncUrl><Probe /></SessionProvider>);
    expect(screen.getByTestId("active-page").textContent).toBe("history");
    fireEvent.click(screen.getByRole("button", { name: "Go investigate" }));
    expect(screen.getByTestId("active-page").textContent).toBe("investigate");
    expect(window.location.pathname).toBe("/investigate");
  });
});
