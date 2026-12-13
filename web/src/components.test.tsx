// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { QueryClientProvider } from "@tanstack/react-query";
import Home, { match } from "./Home";
import { cache, type Schema } from "./api";
import { source } from "./Evidence";
import { money } from "./Pay";
afterEach(() => {
  cleanup();
  cache.clear();
  vi.unstubAllGlobals();
});
describe("demo composer", () => {
  it("keeps unsupported constraints out of synthetic results", () => {
    expect(match("Data Analyst\nBangalore")?.[0]).toBe("analyst");
    expect(match("Data Analyst in Bengaluru remote")).toBeUndefined();
    expect(match("Engineer — Texas")?.[0]).toBe("ambiguous");
  });
  it("validates inline and lets a visitor populate a search without submitting", () => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );
    cache.setQueryData(["preferences"], { review: false, currency: "" });
    cache.setQueryData(["history", 0, 4], []);
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    render(
      <MemoryRouter>
        <QueryClientProvider client={cache}>
          <Home />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByText("Research market"));
    expect(screen.getByRole("alert").textContent).toContain("Enter a role");
    fireEvent.click(screen.getByText("Registered Nurse"));
    expect(
      (screen.getByRole("textbox") as HTMLTextAreaElement).value,
    ).toContain("Toronto");
    expect(fetch).not.toHaveBeenCalled();
  });
});
it("restricts source links to web protocols", () => {
  expect(source("javascript:alert(1)")).toBeUndefined();
  expect(source("//example.org")).toBeUndefined();
  expect(source("https://example.org/")).toBe("https://example.org/");
});
it("uses LPA only for annual INR and keeps absent values distinct", () => {
  const c = { currency: "INR", period: "annual" } as Schema["Compensation"];
  expect(money("1700000", c)).toBe("₹17 LPA");
  expect(money("1700000", { ...c, period: "monthly" })).toBe("INR 17,00,000");
  expect(money(null, c)).toBe("Unavailable");
});
