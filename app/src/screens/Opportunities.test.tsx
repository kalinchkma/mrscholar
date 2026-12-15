import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../lib/api";
import { EMPTY_FILTERS, type OppFilters } from "../lib/filters";
import type { Opportunity } from "../lib/types";

const apiJson = vi.fn();
vi.mock("../lib/api", async (orig) => ({
  ...(await orig<typeof import("../lib/api")>()),
  apiJson: (...a: unknown[]) => apiJson(...a),
  apiFetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) }),
}));

import { Opportunities } from "./Opportunities";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const opp = (id: number, extra: Partial<Opportunity> = {}) =>
  ({
    id, title: `Grant ${id}`, type: "scholarship", status: "active", verification: "verified", country: "DE", university_id: null,
    university_name: "TU Berlin", fields: [], degree_levels: [], funding_type: "full", amount_text: null, app_fee_amount: 0, fee_waiver: false,
    deadlines: [], match: null, ...extra,
  }) as unknown as Opportunity;

let root: Root;
let host: HTMLElement;
let posts: number[];
let failIds: number[];
let tracked: number[];
let listError: boolean;
let listHang: boolean;
let listItems: Opportunity[];
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const byText = (sel: string, text: string) => [...host.querySelectorAll<HTMLElement>(sel)].find((e) => e.textContent?.includes(text));
const click = (el: Element | undefined) => act(async () => { el?.dispatchEvent(new MouseEvent("click", { bubbles: true })); });

async function show(filters: OppFilters = EMPTY_FILTERS, setFilters: (f: OppFilters) => void = () => undefined) {
  await act(async () => root.render(<Opportunities filters={filters} setFilters={setFilters} defaults={EMPTY_FILTERS} onOpen={() => undefined} />));
  await flush();
}

beforeEach(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  posts = [];
  failIds = [];
  tracked = [];
  listError = false;
  listHang = false;
  listItems = [opp(1, { match: { score: 82, reasons: [] } }), opp(2), opp(3)];
  apiJson.mockReset();
  apiJson.mockImplementation((path: string, init?: RequestInit) => {
    if (path.startsWith("/opportunities?") && listHang) return new Promise(() => undefined);
    if (path.startsWith("/opportunities?")) return listError ? Promise.reject(new Error("backend down")) : Promise.resolve({ items: listItems, total: listItems.length, limit: 25, offset: 0 });
    if (path.startsWith("/applications") && init?.method === "POST") {
      const id = JSON.parse(String(init.body)).opportunity_id as number;
      posts.push(id);
      return failIds.includes(id) ? Promise.reject(new ApiError(500, "boom")) : Promise.resolve({ id: 100 + id, opportunity_id: id });
    }
    if (path.startsWith("/applications")) {
      const items = tracked.map((opportunity_id) => ({ id: 50 + opportunity_id, opportunity_id }));
      return Promise.resolve({ items, total: items.length, limit: 200, offset: 0 });
    }
    if (path.startsWith("/universities")) return Promise.resolve({ items: [], total: 0 });
    if (path === "/vocab") return Promise.resolve({ fields: [], countries: [{ code: "DE", name: "Germany" }], funding_types: [], opportunity_types: [] });
    return Promise.resolve({});
  });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("Opportunities", () => {
  it("shows the result count, match score and tracked badge", async () => {
    tracked = [2];
    await show();
    expect(host.textContent).toContain("3 results");
    expect(host.textContent).toContain("Match 82%");
    expect(host.querySelectorAll("li")[1].textContent).toContain("Tracked");
    expect(host.textContent).not.toContain("Track selected");
  });

  it("bulk tracks the selection and reports the counts, skipping already tracked", async () => {
    tracked = [2];
    await show();
    for (const t of ["Grant 1", "Grant 2", "Grant 3"]) await click(host.querySelector(`[aria-label="Select ${t}"]`)!);
    expect(host.textContent).toContain("3 selected");
    await click(byText("button", "Track selected (3)"));
    await flush();
    expect(posts.sort()).toEqual([1, 3]);
    expect(host.querySelector("[role=status]")?.textContent).toBe("2 added, 1 already tracked");
    expect(host.textContent).not.toContain("Track selected");
  });

  it("reports a partial failure and keeps the failed one selected", async () => {
    failIds = [3];
    await show();
    await click(host.querySelector('[aria-label="Select Grant 1"]')!);
    await click(host.querySelector('[aria-label="Select Grant 3"]')!);
    await click(byText("button", "Track selected (2)"));
    await flush();
    expect(host.querySelector("[role=alert]")?.textContent).toContain("1 added, 1 failed");
    expect(byText("button", "Track selected (1)")).toBeTruthy();
    expect(host.querySelector('[aria-label="Select Grant 3"]')?.getAttribute("data-state")).toBe("checked");
  });

  it("clears the selection", async () => {
    await show();
    await click(host.querySelector('[aria-label="Select Grant 1"]')!);
    await click(byText("button", "Clear"));
    expect(host.textContent).not.toContain("Track selected");
  });

  it("selects the whole page", async () => {
    await show();
    await click(byText("button", "Select this page"));
    expect(byText("button", "Track selected (3)")).toBeTruthy();
  });

  it("shows active filter chips and removes one", async () => {
    const setFilters = vi.fn();
    await show({ ...EMPTY_FILTERS, free_to_apply: true, countries: ["DE"] }, setFilters);
    expect(host.querySelector('[aria-label="Active filters"]')?.textContent).toContain("Free to apply");
    await click(host.querySelector('[aria-label="Remove filter Free to apply"]')!);
    expect(setFilters).toHaveBeenCalledWith(expect.objectContaining({ free_to_apply: false, countries: ["DE"] }));
    await click(byText("button", "Clear all"));
    expect(setFilters).toHaveBeenLastCalledWith(expect.objectContaining({ free_to_apply: false, countries: [] }));
  });

  it("shows a loading skeleton", async () => {
    listHang = true;
    await show();
    expect(host.querySelector('[aria-label="Loading opportunities"]')).toBeTruthy();
  });

  it("shows an error with retry", async () => {
    listError = true;
    await show();
    expect(host.textContent).toContain("backend down");
    expect(byText("button", "Try again")).toBeTruthy();
  });

  it("shows the empty state", async () => {
    listItems = [];
    await show();
    expect(host.textContent).toContain("No opportunities match");
  });
});
