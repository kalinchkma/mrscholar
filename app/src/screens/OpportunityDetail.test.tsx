import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { toIsoDate } from "../lib/format";
import type { Opportunity } from "../lib/types";

const apiJson = vi.fn();
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), apiJson: (...a: unknown[]) => apiJson(...a) }));

import { OpportunityDetail } from "./OpportunityDetail";
import { buildFacts, deadlineInfo, fitFor } from "./opportunity/facts";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const inDays = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return toIsoDate(d);
};

const base = {
  id: 1, title: "Test Scholarship", type: "scholarship", status: "active", verification: "verified", country: null,
  university_id: null, university_name: null, university_tier: null, fields: [], degree_levels: [], funding_type: "unknown",
  amount_text: null, amount_value: null, amount_currency: null, app_fee_amount: null, app_fee_currency: null, fee_waiver: false,
  fee_waiver_text: null, description: null, intake: null, official_url: null, last_checked: null, first_seen: "2026-01-01T00:00:00Z",
  deadlines: [], documents: [], eligibility: {}, english_tests: null, how_to_apply: null, apply_url: null, duration: null,
  match: null, sources: [], university: null,
} as unknown as Opportunity;

let root: Root;
let host: HTMLElement;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

async function show(o: Opportunity) {
  apiJson.mockImplementation((path: string) => {
    if (path === `/opportunities/${o.id}`) return Promise.resolve(o);
    if (path.includes("/changes") || path.startsWith("/applications")) return Promise.resolve({ items: [], total: 0 });
    return Promise.resolve([]);
  });
  await act(async () => root.render(<OpportunityDetail id={o.id} onBack={() => undefined} onTracker={() => undefined} />));
  await flush();
}
const tiles = () => [...host.querySelectorAll("[data-fact]")].map((n) => n.getAttribute("data-fact"));

beforeEach(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  apiJson.mockReset();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("OpportunityDetail", () => {
  it("collapses missing fields: no tiles, no Unknown wall, compact hints", async () => {
    await show({ ...base, official_url: "https://example.org" });
    expect(host.querySelector("h1")?.textContent).toBe("Test Scholarship");
    expect(tiles()).toEqual([]);
    expect(host.querySelector('[aria-label="Key facts"]')).toBeNull();
    expect(host.textContent).not.toMatch(/unknown/i);
    expect(host.textContent).toContain("Funding not stated");
    expect(host.textContent).toContain("Eligibility is not stated");
    expect(host.textContent).toContain("Application steps are not listed here");
  });

  it("renders tiles only for fields with data", async () => {
    await show({ ...base, country: "Germany", amount_value: 1200, amount_currency: "EUR", funding_type: "full", duration: "2 years" });
    expect(tiles()).toEqual(["amount", "funding", "country", "duration"]);
    expect(host.textContent).toContain("1,200 EUR");
    expect(host.textContent).toContain("Fully funded");
    expect(host.textContent).not.toContain("Funding not stated");
  });

  it("uses the warning state when the deadline is under 14 days away", async () => {
    await show({ ...base, deadlines: [{ id: 1, date: inDays(5), is_rolling: false, round: null, note: null }] as Opportunity["deadlines"] });
    const tile = host.querySelector('[data-fact="deadline"]');
    expect(tile?.getAttribute("data-tone")).toBe("warn");
    expect(tile?.textContent).toContain("5 days left");
    expect(host.textContent).toContain("Closing soon");
  });

  it("does not warn when the deadline is far away", async () => {
    await show({ ...base, deadlines: [{ id: 1, date: inDays(60), is_rolling: false, round: null, note: null }] as Opportunity["deadlines"] });
    expect(host.querySelector('[data-fact="deadline"]')?.getAttribute("data-tone")).toBe("plain");
    expect(host.textContent).toContain("Open");
    expect(host.textContent).not.toContain("Closing soon");
  });

  it("shows the match ring with an accessible name and the reasons in the side card", async () => {
    await show({ ...base, eligibility: { min_gpa: 3.2 }, match: { score: 82, reasons: [{ label: "GPA ok", ok: true }, { label: "Age", ok: false }] } });
    expect(host.querySelector('button[aria-label^="Match score 82 out of 100"]')).not.toBeNull();
    expect(host.textContent).toContain("Why it matches you");
    expect(host.querySelector('[aria-label="Met"]')).not.toBeNull();
  });

  it("numbers the how-to-apply steps and keeps the apply link safe", async () => {
    await show({ ...base, how_to_apply: "Create account\nUpload CV", apply_url: "javascript:alert(1)" });
    expect(host.querySelectorAll("ol li")).not.toHaveLength(0);
    expect(host.textContent).toContain("Upload CV");
    expect(host.querySelector('a[href^="javascript"]')).toBeNull();
  });

  it("shows an error with Back and retry", async () => {
    apiJson.mockRejectedValue(new Error("boom"));
    await act(async () => root.render(<OpportunityDetail id={9} onBack={() => undefined} onTracker={() => undefined} />));
    await flush();
    expect(host.textContent).toContain("boom");
    expect(host.textContent).toContain("Back");
  });
});

describe("facts helpers", () => {
  it("derives phases", () => {
    expect(deadlineInfo({ ...base, deadlines: [{ id: 1, date: inDays(-3), is_rolling: false }] as never }).phase).toBe("closed");
    expect(deadlineInfo({ ...base, deadlines: [{ id: 1, date: null, is_rolling: true }] as never }).phase).toBe("rolling");
    expect(deadlineInfo(base).phase).toBeNull();
    expect(buildFacts(base)).toEqual([]);
  });
  it("maps requirements to match reasons", () => {
    const reasons = [{ label: "Your CGPA meets the minimum", ok: true }, { label: "IELTS score missing", ok: null }];
    expect(fitFor("min_gpa", reasons)).toBe(true);
    expect(fitFor("english:IELTS", reasons)).toBeNull();
    expect(fitFor("age_limit", reasons)).toBeUndefined();
  });
});
