// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { QueryClientProvider } from "@tanstack/react-query";
import Home, { match } from "./Home";
import { cache, connect, type Brief, type Schema } from "./api";
import { source } from "./Evidence";
import Compensation, { money } from "./Pay";
import { percent } from "./shared";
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
it("renders the exported disclosure once without assuming annual pay", () => {
  const explanation =
    "5 of 41 advertisements disclosed pay. Their pay periods could not be verified, so an annual salary benchmark is unavailable.";
  const b = {
    postings: { a: { employer: "Example firm" } },
    compensation: {
      disclosure: { count: 5 },
      comparable: { count: 0 },
      explanation,
      outlier_ids: [],
      observations: [
        {
          posting_id: "a",
          display: "₹6,00,000",
          period: "unknown",
          currency: "INR",
          reason: "Pay period not verified",
        },
      ],
    },
  } as unknown as Brief;
  const { container } = render(<Compensation b={b} inspect={vi.fn()} />);
  expect(screen.getAllByText(explanation)).toHaveLength(1);
  expect(container.textContent).toContain("Example firm");
  expect(container.textContent).toContain("₹6,00,000");
  expect(container.textContent).not.toMatch(/LPA|Pay period not verified/);
  expect(percent(12.19512)).toBe("12.2%");
});
it("starts operator research only on submit with no client model allowance", async () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  const fetch = vi
    .fn()
    .mockImplementation(
      async (_, init) =>
        new Response(
          JSON.stringify(init.method === "POST" ? { id: "fixture" } : []),
        ),
    );
  vi.stubGlobal("fetch", fetch);
  await connect("fixture");
  cache.setQueryData(["preferences"], { review: false, currency: "" });
  cache.setQueryData(["history", 0, 4], []);
  fetch.mockClear();
  const { container } = render(
    <MemoryRouter>
      <QueryClientProvider client={cache}>
        <Home />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  expect([...container.querySelectorAll('input[type="checkbox"]')]).toEqual([
    screen.getByLabelText("Review search plan"),
  ]);
  expect(container.textContent).not.toMatch(
    /maximum gemini calls|authorize gemini/i,
  );
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "Data Analyst in bangalore" },
  });
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Research market"));
  await waitFor(() =>
    expect(
      fetch.mock.calls.filter(([, init]) => init.method === "POST"),
    ).toHaveLength(1),
  );
  const request = fetch.mock.calls[0][1];
  expect(request.method).toBe("POST");
  expect(JSON.parse(request.body)).toEqual({
    case: "live",
    original: "Data Analyst in bangalore",
    target: 30,
  });
});
