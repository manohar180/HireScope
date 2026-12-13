import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
const button = (p: Page, name: string) =>
  p.getByRole("button", { name }).first();
const click = (p: Page, name: string) => button(p, name).click();
const link = (p: Page, name: string) =>
  p.getByRole("link", { name, exact: true }).first().click();
const shot = async (p: Page, name: string) => {
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({
    path: "private/review/" + name + ".png",
    fullPage: name !== "drawer",
  });
};
const widths = [
  [1440, 900],
  [1920, 1080],
  [1366, 768],
  [1024, 768],
  [768, 1024],
  [390, 844],
  [360, 800],
];
async function sizes(p: Page, name: string) {
  for (const [width, height] of widths) {
    await p.setViewportSize({ width, height });
    await shot(p, name + width);
    if (name === "overview") {
      expect(
        await p
          .locator(".scale > div")
          .evaluateAll((nodes) =>
            nodes.every((node) => node.clientHeight <= 52),
          ),
      ).toBe(true);
    }
    expect(
      await p.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
  }
  await p.setViewportSize({ width: 1440, height: 900 });
}
async function start(p: Page, request: string) {
  await link(p, "New research");
  await p.getByRole("textbox").fill(request);
  await click(p, "Research market");
  await expect(p).toHaveURL(/research\//);
}
test("public build stays in the synthetic workspace", async ({ page: p }) => {
  test.skip(
    process.env.HIRESCOPE_PUBLIC_DEMO !== "1",
    "Only applies to the dedicated demo server",
  );
  await p.addInitScript(() => sessionStorage.setItem("privateMode", "1"));
  await p.goto("/operator");
  await expect(p.getByText("Demo workspace")).toBeVisible();
  await expect(p.getByText("Operator token")).toHaveCount(0);
  await click(p, "View all examples");
  await expect(p.getByRole("dialog").locator(".pick")).toHaveCount(11);
  await click(p, "Data Analyst");
  await click(p, "Research market");
  await click(p, "Approve one search");
  await expect(p.getByText("Market summary")).toBeVisible();
  await p.reload();
  await expect(p.getByText("Synthetic demo", { exact: true })).toBeVisible();
  await link(p, "Skills");
  await expect(button(p, "SQL")).toBeVisible();
});
test("market brief and downloads", async ({ page: p, browser }) => {
  await p.goto("/");
  await expect(p.getByText("Example searches")).toBeVisible();
  await sizes(p, "landing");
  await click(p, "Senior Software Engineer");
  await expect(p.getByRole("textbox")).toHaveValue(
    "Senior Software Engineer in Bengaluru",
  );
  let creates = 0;
  p.on("request", (r) => {
    if (r.url().endsWith("/research") && r.method() === "POST") creates++;
  });
  await button(p, "Research market").dblclick();
  await expect(
    p.getByRole("heading", { name: "Senior Software Engineer in Bengaluru" }),
  ).toBeVisible();
  await shot(p, "progress");
  await expect(button(p, "Approve one search")).toBeVisible();
  await p.reload();
  await button(p, "Approve one search").dblclick();
  await expect(p.getByText("Market summary")).toBeVisible();
  expect(creates).toBe(1);
  await expect(p.getByText("₹17 LPA").first()).toBeVisible();
  await sizes(p, "overview");
  const other = await browser.newPage();
  await other.goto(p.url());
  await expect(other.getByText(/unavailable in this session/)).toBeVisible();
  await other.close();
  for (const [tab, row] of [
    ["Compensation", "Salary evidence"],
    ["Skills", "Python"],
    ["Employers", "Example firm 1"],
    ["Evidence", "Senior Software Engineer"],
    ["Research details", ""],
  ]) {
    await link(p, tab);
    await shot(p, tab);
    if (!row) continue;
    if (tab === "Compensation") {
      await p.getByText("P25", { exact: true }).hover();
      await expect(p.getByRole("tooltip")).toBeVisible();
      await p.locator(".pick").first().click();
    } else await click(p, row);
    await expect(p.getByRole("dialog")).toContainText("Example firm");
    if (tab === "Evidence") {
      await expect(
        p.getByRole("dialog").getByText("1 supporting ad", { exact: true }),
      ).toBeVisible();
      await expect(p.getByRole("dialog")).toContainText(
        "The title matches the requested occupation",
      );
    }
    if (tab === "Skills") await shot(p, "drawer");
    await p.keyboard.press("Escape");
  }
  await click(p, "Export");
  for (const f of ["JSON", "Markdown"]) {
    const event = p.waitForEvent("download");
    await click(p, "Download " + f);
    const content = await readFile(await (await event).path(), "utf8");
    expect(content).toContain("Senior Software Engineer");
    expect(content).toContain("synthetic");
    if (f === "JSON")
      expect(Number(JSON.parse(content).compensation.median)).toBe(1700000);
    else expect(content).toContain("17.0 LPA");
  }
  await p.keyboard.press("Escape");
  await link(p, "Research history");
  await expect(p.locator(".list a")).toHaveCount(1);
  await shot(p, "history");
});
test("clarify, plan, decline expansion and preferences", async ({
  page: p,
}) => {
  await p.goto("/");
  await link(p, "Preferences");
  await p.getByRole("combobox").selectOption("USD");
  await p.getByRole("checkbox").check();
  await click(p, "Save preferences");
  await expect(p.getByText("Preferences saved.")).toBeVisible();
  await p.reload();
  await expect(p.getByRole("combobox")).toHaveValue("USD");
  await link(p, "New research");
  await click(p, "View all examples");
  await click(p, "Engineer in Texas");
  await click(p, "options");
  await p.getByLabel("Target advertisements").fill("30");
  await p.getByRole("textbox").press("Enter");
  await expect(button(p, "Continue research")).toBeVisible();
  const url = p.url();
  await shot(p, "clarification");
  await click(p, "Continue research");
  await click(p, "Approve plan");
  await click(p, "Approve one search");
  await click(p, "Finish with current results");
  await expect(p.getByText("Market summary")).toBeVisible();
  expect(p.url()).toBe(url);
  await link(p, "Research details");
  await expect(p.locator("main")).toContainText("Houston");
});
test("lost create response, cancellation, sparse pay and recovery", async ({
  page: p,
}) => {
  await p.goto("/");
  const keys: string[] = [];
  await p.route("**/api/v1/research", async (r) => {
    keys.push(r.request().headers()["idempotency-key"]);
    if (keys.length === 1) {
      await r.fetch();
      await r.abort();
    } else await r.continue();
  });
  await p.getByRole("textbox").fill("Data Analyst in Bengaluru");
  await click(p, "Research market");
  await expect(p.getByRole("alert")).toBeVisible();
  await click(p, "Research market");
  await expect(button(p, "Approve one search")).toBeVisible();
  expect(keys[0]).toBe(keys[1]);
  await click(p, "Cancel research");
  await expect(p.getByText("Research cancelled.")).toBeVisible();
  await start(p, "Organ Builder in London");
  await click(p, "Approve one search");
  await click(p, "Finish with current results");
  await expect(p.getByText("Too little comparable pay data")).toBeVisible();
  await link(p, "Compensation");
  await shot(p, "sparse");
  await link(p, "New research");
  await click(p, "View all examples");
  await click(p, "Retry analysis");
  await click(p, "Research market");
  await click(p, "Approve one search");
  await expect(p.getByText(/Partial analysis/)).toBeVisible();
  await expect(p.locator("h1")).toHaveCount(1);
  await expect(p.getByRole("link", { name: "Edit request" })).toHaveCount(1);
  await expect(
    p.getByRole("button", { name: "Retry analysis with saved ads" }),
  ).toHaveCount(1);
  await link(p, "Research details");
  await expect(p.getByText("Source text checks")).toBeVisible();
  await expect(p.getByText("Model skill assessments")).toBeVisible();
  await link(p, "Overview");
  await click(p, "Retry analysis with saved ads");
  await expect(p.getByText(/Partial analysis/)).toHaveCount(0);
  await expect(p.getByText("Market summary")).toBeVisible();
  await p.setViewportSize({ width: 360, height: 800 });
  await link(p, "Research history");
  await expect(p.locator(".list a")).toHaveCount(3);
  await p.locator(".list a").first().click();
  await link(p, "Skills");
  await click(p, "Python");
  await expect(p.getByRole("dialog")).toBeVisible();
  expect(new Set(keys).size).toBe(3);
});
test("lost approval, no matches and a fresh identical request", async ({
  page: p,
}) => {
  await p.goto("/");
  await start(p, "Marine Biologist in London");
  const first = p.url();
  let approvals = 0;
  await p.route("**/resume", async (route) => {
    approvals++;
    if (approvals === 1) {
      await route.fetch();
      await route.abort();
    } else await route.continue();
  });
  await button(p, "Approve one search").press("Enter");
  await expect(p.getByText(/Only 0 of/)).toBeVisible();
  await expect(button(p, "Finish with current results")).toBeVisible();
  await expect(p.getByRole("alert")).toHaveCount(0);
  expect(approvals).toBe(1);
  await button(p, "Finish with current results").press("Enter");
  await expect(
    p.getByText(/No relevant ads|no confirmed matches/),
  ).toBeVisible();
  await start(p, "Marine Biologist in London");
  expect(p.url()).not.toBe(first);
  await click(p, "Cancel research");
  await link(p, "Research history");
  await expect(p.locator(".list a")).toHaveCount(2);
});
