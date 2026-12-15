import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../lib/api";
import { makeTasks } from "./professors/testHarness";

const apiJson = vi.fn();
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), apiJson: (...a: unknown[]) => apiJson(...a) }));
vi.mock("@/components/MultiSelect", () => ({
  MultiSelect: ({ label, onChange }: { label: string; onChange: (v: string[]) => void }) => (
    <button type="button" onClick={() => onChange([label === "Country" ? "de" : label === "Topic" ? "robotics" : "accepting"])}>{`pick ${label}`}</button>
  ),
}));
vi.mock("@/components/SearchSelect", () => ({
  SearchSelect: ({ label, onChange }: { label: string; onChange: (v: string) => void }) => <button type="button" onClick={() => onChange("FR")}>{`pick ${label}`}</button>,
}));
vi.mock("./professors/UniversityPicker", () => ({
  UniversityPicker: ({ label, onChange }: { label: string; onChange: (v: string[]) => void }) => <button type="button" onClick={() => onChange(["7"])}>{`pick ${label}`}</button>,
}));

import { Professors } from "./Professors";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const prof = (id: number, extra: Record<string, unknown> = {}) => ({
  id, name: `Prof ${id}`, university_id: 7, department: "CS", position: "Professor", lab_name: null, lab_url: null, email: null, orcid: null, scholar_id: null, openalex_id: "A1",
  topics: ["ai"], citations: 1200, h_index: 30, accepting_status: "unknown", last_refreshed: null, country_code: "DE", homepage_url: null, links: [], works_count: 80,
  recent_works: [], keywords: ["robotics", "vision"], enriched_at: null, has_contact: true, contact: [{ kind: "email", label: "a@b.org", url: "mailto:a@b.org" }, { kind: "homepage", label: "Home", url: "https://x.org" }], ...extra,
});
const coverage = { universities: 100, universities_with_professors: 12, professors: 340, with_email: 50, with_homepage: 90, enriched: 10 };

let root: Root;
let host: HTMLElement;
let tasks: ReturnType<typeof makeTasks>;
let listCalls: string[];
let items: ReturnType<typeof prof>[];
let total: number;
let postError: ApiError | null;
let posts: { path: string; body: unknown }[];
let ui: ReactNode;

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const button = (text: string) => [...host.querySelectorAll<HTMLElement>("button")].find((b) => b.textContent?.trim() === text) ?? [...host.querySelectorAll<HTMLElement>("button")].find((b) => b.textContent?.trim().startsWith(text));
const click = (el: Element | null | undefined) => act(async () => { el?.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const render = () => act(async () => root.render(<tasks.Provider>{ui}</tasks.Provider>));
const lastList = () => new URLSearchParams(listCalls[listCalls.length - 1].split("?")[1] ?? "");

beforeEach(() => {
  items = [prof(1), prof(2, { has_contact: false, contact: [], keywords: [] })];
  total = 2;
  postError = null;
  posts = [];
  listCalls = [];
  tasks = makeTasks();
  ui = <Professors />;
  apiJson.mockReset();
  apiJson.mockImplementation((path: string, init?: RequestInit) => {
    if (path.startsWith("/professors/discovery")) {
      if (init?.method === "POST") {
        posts.push({ path, body: JSON.parse(String(init.body)) });
        return postError ? Promise.reject(postError) : Promise.resolve({ job_id: "j1", status: "queued" });
      }
      return Promise.resolve({ active: null, recent_jobs: [], last_sweep: null, coverage });
    }
    if (path.startsWith("/professors?")) {
      listCalls.push(path);
      const offset = Number(new URLSearchParams(path.split("?")[1]).get("offset") ?? 0);
      return Promise.resolve({ items: offset ? [prof(3)] : items, total, limit: 24, offset });
    }
    if (path.startsWith("/facets/professors")) return Promise.resolve({ countries: [], universities: [{ value: "7", label: "TU Berlin", count: 2 }], topics: [], accepting_statuses: [], positions: [] });
    if (path.startsWith("/outreach-emails")) return Promise.resolve({ items: [], total: 0, limit: 200, offset: 0 });
    if (path === "/vocab") return Promise.resolve({ fields: [], countries: [{ code: "DE", name: "Germany" }], topics: [] });
    return Promise.resolve({ items: [], total: 0 });
  });
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  tasks.bind(() => void render());
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

async function show() {
  await render();
  await flush();
}

describe("Professors list", () => {
  it("shows coverage, the count and cards with university, country, chips and contact badges", async () => {
    await show();
    expect(host.querySelector('[aria-label="Coverage"]')?.textContent).toContain("12 of 100");
    expect(host.querySelector('[aria-label="Coverage"]')?.textContent).toContain("340");
    expect(host.textContent).toContain("2 professors");
    const card = host.querySelectorAll('ul[aria-label="Professors"] > li')[0];
    expect(card.textContent).toContain("TU Berlin, Germany");
    expect(card.textContent).toContain("robotics");
    expect(card.textContent).toContain("Has contact");
    expect(card.textContent).toContain("Email");
    expect(card.textContent).toContain("Website");
    expect(host.querySelectorAll('ul[aria-label="Professors"] > li')[1].textContent).toContain("No contact found yet");
  });

  it("turns filters, has_contact and sort into request parameters", async () => {
    await show();
    await click(button("pick Country"));
    expect(lastList().getAll("countries")).toEqual(["DE"]);
    await click(button("pick Topic"));
    expect(lastList().getAll("topics")).toEqual(["robotics"]);
    await click(button("pick University"));
    expect(lastList().getAll("university_ids")).toEqual(["7"]);
    await click(button("pick Taking students"));
    expect(lastList().getAll("accepting_statuses")).toEqual(["accepting"]);
    await click(host.querySelector('[role="checkbox"]'));
    expect(lastList().get("has_contact")).toBe("true");
    const sort = host.querySelector<HTMLSelectElement>("#prof-sort")!;
    await act(async () => {
      sort.value = "citations";
      sort.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(lastList().get("sort")).toBe("citations");
    expect(lastList().get("has_contact")).toBe("true");
  });

  it("debounces the search box", async () => {
    await show();
    const before = listCalls.length;
    const input = host.querySelector<HTMLInputElement>("#prof-search")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "ada");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(listCalls.length).toBe(before);
    await act(async () => { await new Promise((r) => setTimeout(r, 450)); });
    expect(lastList().get("q")).toBe("ada");
  });

  it("loads more and appends the next page", async () => {
    total = 3;
    await show();
    expect(host.textContent).toContain("Load more (2 of 3)");
    await click(button("Load more"));
    await flush();
    expect(lastList().get("offset")).toBe("2");
    expect(host.textContent).toContain("Prof 3");
    expect(button("Load more")).toBeUndefined();
  });

  it("shows an empty state that points to discovery", async () => {
    items = [];
    total = 0;
    await show();
    expect(host.textContent).toContain("No professors yet");
    expect(button("Run discovery")).toBeTruthy();
  });

  it("shows a different empty state when filters match nothing and can clear them", async () => {
    await show();
    items = [];
    total = 0;
    await click(button("pick Country"));
    expect(host.textContent).toContain("No professors match these filters");
    items = [prof(1)];
    total = 1;
    await click(button("Clear filters"));
    expect(lastList().has("countries")).toBe(false);
  });
});

describe("Professor discovery", () => {
  it("starts a university search, shows progress, then the created and updated counts", async () => {
    await show();
    expect(button("Find professors")).toHaveProperty("disabled", true);
    await click(button("pick University to search"));
    await click(button("Find professors"));
    expect(posts).toEqual([{ path: "/professors/discovery", body: { university_id: 7 } }]);
    await act(async () => tasks.setProgress("Reading authors"));
    expect(host.textContent).toContain("1 of 4 - Reading authors");
    expect(button("Searching")).toHaveProperty("disabled", true);
    const before = listCalls.length;
    await act(async () => tasks.finish({ result: { mode: "university", created: 5, updated: 2, professor_ids: [1], universities: 1, authors_seen: 7 } }));
    await flush();
    expect(host.textContent).toContain("Search finished: 5 new, 2 updated.");
    expect(listCalls.length).toBeGreaterThan(before);
  });

  it("starts a country search with country_code", async () => {
    await show();
    const mode = host.querySelector<HTMLSelectElement>("#disc-mode")!;
    await act(async () => {
      mode.value = "country";
      mode.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await click(button("pick Country to search"));
    await click(button("Find professors"));
    expect(posts[0].body).toEqual({ country_code: "FR" });
  });

  it("explains 409 and 404 errors", async () => {
    await show();
    await click(button("pick University to search"));
    postError = new ApiError(409, "busy");
    await click(button("Find professors"));
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("already running");
    postError = new ApiError(404, "none");
    await click(button("Find professors"));
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("No universities");
  });
});
