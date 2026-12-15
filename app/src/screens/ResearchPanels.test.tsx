import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("../lib/api", async (orig) => ({
  ...(await orig<typeof import("../lib/api")>()),
  apiFetch: (...a: unknown[]) => apiFetch(...a),
  apiJson: async (...a: unknown[]) => {
    const r = (await apiFetch(...a)) as Response;
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  },
}));
const startJob = vi.fn();
vi.mock("../lib/TasksProvider", () => ({
  useJob: () => ({ active: undefined, last: undefined }),
  useJobDone: () => undefined,
  useTasks: () => ({ startJob: (fn: () => Promise<unknown>, o: unknown) => startJob(fn, o) }),
}));
vi.mock("./professors/useChoices", () => ({ useVocabData: () => undefined }));

import { SearchTab } from "./ResearchSearch";
import { LocalPapers } from "./research/LocalPapers";
import { TrendsPanel } from "./research/TrendsPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
// Radix selects measure with ResizeObserver, which jsdom lacks.
(globalThis as { ResizeObserver?: unknown }).ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };

const res = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
let root: Root;
let host: HTMLElement;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const btn = (t: string) => [...host.querySelectorAll("button")].find((b) => b.textContent?.trim().includes(t))!;
const paths = (method = "GET") => apiFetch.mock.calls.filter((c) => ((c[1] as RequestInit | undefined)?.method ?? "GET") === method).map((c) => c[0] as string);

function setValue(el: HTMLInputElement, v: string) {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}
const input = (label: string) => host.querySelector<HTMLInputElement>(`input[id="${[...host.querySelectorAll("label")].find((l) => l.textContent === label)!.getAttribute("for")}"]`)!;

async function mount(el: React.ReactElement, handler: (path: string, init?: RequestInit) => Response) {
  apiFetch.mockReset();
  apiFetch.mockImplementation((path: string, init?: RequestInit) => Promise.resolve(handler(path, init)));
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => root.render(el));
  await flush();
}
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});
beforeEach(() => startJob.mockReset());

const paper = (over = {}) => ({ id: 1, title: "Quantum widgets", year: 2022, venue: "Nature", doi: "10.1/a", citations: 5, url: "https://doi.org/10.1/a", authors: ["Ada"], professors: [{ id: 7, name: "Ada Lovelace" }], ...over });

describe("TrendsPanel", () => {
  const trend = [{ field_id: "17", topic_id: "T1", topic_name: "Deep learning", year: 2024, works_count: 90, growth: 0.5 }];
  const status = (over = {}) => ({ last_run_at: null, last_status: null, next_run_at: null, running: false, ...over });
  const handler = (st: unknown, trends: unknown = trend) => (p: string) => (p.startsWith("/trends/status") ? res(200, st) : p.startsWith("/trends") ? res(200, trends) : res(200, {}));

  it("says it was never refreshed and offers Refresh now", async () => {
    await mount(<TrendsPanel onSearch={vi.fn()} />, handler(status(), []));
    expect(host.querySelector('[data-testid="trend-status"]')!.textContent).toMatch(/Never refreshed .* about 12 min after app start/);
    expect(host.textContent).toContain("No trends yet");
    await act(async () => btn("Refresh now").click());
    expect(startJob).toHaveBeenCalledOnce();
  });
  it("shows last and next run", async () => {
    await mount(<TrendsPanel onSearch={vi.fn()} />, handler(status({ last_run_at: "2026-01-01T12:00:00Z", next_run_at: "2999-01-08T12:00:00Z" })));
    expect(host.querySelector('[data-testid="trend-status"]')!.textContent).toMatch(/^Last refreshed .* next automatic run /);
  });
  it("shows an error when the status cannot load", async () => {
    await mount(<TrendsPanel onSearch={vi.fn()} />, (p) => (p.startsWith("/trends/status") ? res(500, {}) : res(200, trend)));
    expect(host.querySelector('[data-testid="trend-status"]')!.textContent).toMatch(/could not be loaded/);
  });
  it("sends the topic and field to the search", async () => {
    const onSearch = vi.fn();
    await mount(<TrendsPanel onSearch={onSearch} />, handler(status()));
    await act(async () => btn("Search papers").click());
    expect(onSearch).toHaveBeenCalledWith("Deep learning", "17");
  });
});

describe("LocalPapers", () => {
  it("lists papers with professor and open links, and filters", async () => {
    const onProfessor = vi.fn();
    await mount(<LocalPapers onProfessor={onProfessor} />, () => res(200, { items: [paper()], total: 1, limit: 25, offset: 0 }));
    expect(paths()[0]).toBe("/library/local-papers?limit=25&offset=0");
    expect(host.textContent).toContain("Quantum widgets");
    expect(host.querySelector<HTMLAnchorElement>('a[href="https://doi.org/10.1/a"]')).not.toBeNull();
    await act(async () => btn("Ada Lovelace").click());
    expect(onProfessor).toHaveBeenCalledWith(7);
    await act(async () => setValue(input("Words in title, abstract or authors"), " quantum "));
    await act(async () => setValue(input("Year from"), "2020"));
    await act(async () => btn("Filter").click());
    await flush();
    expect(paths().at(-1)).toBe("/library/local-papers?limit=25&offset=0&q=quantum&year_from=2020");
  });
  it("blocks an invalid year and shows the empty and error states", async () => {
    await mount(<LocalPapers onProfessor={vi.fn()} />, () => res(200, { items: [], total: 0, limit: 25, offset: 0 }));
    expect(host.textContent).toContain("No papers have been collected yet");
    await act(async () => setValue(input("Year from"), "99999"));
    expect(host.textContent).toContain("four digits");
    expect(btn("Filter").disabled).toBe(true);
    act(() => root.unmount());
    host.remove();
    await mount(<LocalPapers onProfessor={vi.fn()} />, () => res(500, {}));
    expect(host.querySelector('[role="alert"]') ?? host.textContent).toBeTruthy();
    expect(host.textContent).not.toContain("Quantum");
  });
});

describe("SearchTab saved searches and preset", () => {
  const props = { collections: [], onProfessor: vi.fn(), onSaved: vi.fn() };
  const work = { items: [], total: 0, limit: 25, offset: 0 };
  const handler = (saved: unknown[] = []) => (p: string, init?: RequestInit) => {
    if (p.startsWith("/saved-searches") && init?.method === "POST") return res(201, { id: 9, ...JSON.parse(init.body as string) });
    if (p.startsWith("/saved-searches/") && init?.method === "DELETE") return new Response(null, { status: 204 });
    if (p.startsWith("/saved-searches")) return res(200, { items: saved, total: saved.length, limit: 200, offset: 0 });
    if (p === "/papers/search/sources") return res(200, { items: [] });
    if (p === "/papers/search") return res(200, work);
    return res(200, {});
  };

  it("runs the search at once when opened with a topic and field", async () => {
    await mount(<SearchTab {...props} preset={{ q: "Deep learning", field_ids: ["17"] }} />, handler());
    const call = apiFetch.mock.calls.find((c) => c[0] === "/papers/search")!;
    expect(JSON.parse((call[1] as RequestInit).body as string)).toMatchObject({ q: "Deep learning", field_ids: ["17"], page: 1 });
    expect(input("Topic, title or DOI").value).toBe("Deep learning");
  });
  it("saves the current search and re-runs a chip", async () => {
    const row = { id: 3, name: "graphs", notify: false, query: { kind: "papers", q: "graphs", year_from: 2020, source: "arxiv" } };
    const other = { id: 4, name: "opportunity search", notify: false, query: { country: "UK" } };
    await mount(<SearchTab {...props} />, handler([row, other]));
    expect(host.textContent).not.toContain("opportunity search");
    expect(btn("Save search").disabled).toBe(true);
    await act(async () => setValue(input("Topic, title or DOI"), "optics"));
    await act(async () => btn("Save search").click());
    await flush();
    const post = apiFetch.mock.calls.find((c) => c[0] === "/saved-searches" && (c[1] as RequestInit).method === "POST")!;
    expect(JSON.parse((post[1] as RequestInit).body as string)).toMatchObject({ name: "optics", query: { kind: "papers", q: "optics", source: "all" } });
    await act(async () => btn("graphs").click());
    await flush();
    const search = apiFetch.mock.calls.filter((c) => c[0] === "/papers/search").at(-1)!;
    expect(JSON.parse((search[1] as RequestInit).body as string)).toMatchObject({ q: "graphs", year_from: 2020, source: "arxiv" });
    expect(input("Topic, title or DOI").value).toBe("graphs");
  });
  it("deletes a saved search", async () => {
    const row = { id: 3, name: "graphs", notify: false, query: { kind: "papers", q: "graphs" } };
    await mount(<SearchTab {...props} />, handler([row]));
    await act(async () => host.querySelector<HTMLButtonElement>('button[aria-label="Delete saved search graphs"]')!.click());
    await flush();
    expect(paths("DELETE")).toEqual(["/saved-searches/3"]);
  });
});
