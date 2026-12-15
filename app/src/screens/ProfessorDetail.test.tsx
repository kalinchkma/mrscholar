import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../lib/api";
import { makeTasks } from "./professors/testHarness";

const apiJson = vi.fn();
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), apiJson: (...a: unknown[]) => apiJson(...a) }));
vi.mock("../components/EmailDraft", () => ({
  DraftStarter: ({ professor }: { professor: { name: string } }) => <p>Draft starter for {professor.name}</p>,
  EmailEditor: () => <p>Email editor</p>,
}));

import { ProfessorDetail } from "./ProfessorDetail";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const base = {
  id: 5, name: "Ada Lovelace", university_id: 7, department: "Computing", position: "Professor", lab_name: null, lab_url: null, email: null, orcid: "0000", scholar_id: null, openalex_id: "A1",
  topics: ["ai"], citations: 1200, h_index: 30, accepting_status: "unknown", last_refreshed: null, country_code: "GB", homepage_url: "https://ada.org", works_count: 80,
  enriched_at: null, has_contact: true, keywords: ["engines"],
  links: [{ label: "Google Scholar", url: "https://scholar.example/ada" }, { label: "Evil link", url: "javascript:alert(1)" }],
  recent_works: [
    { title: "Notes on the engine", year: 1843, venue: "Taylor", doi: "10.1/abc", url: null },
    { title: "Bad work", year: 2000, venue: null, doi: null, url: "javascript:alert(2)" },
  ],
  contact: [
    { kind: "email", label: "ada@x.org", url: "mailto:ada@x.org" },
    { kind: "homepage", label: "Homepage", url: "https://ada.org" },
    { kind: "lab", label: "Evil lab", url: "javascript:alert(3)" },
    { kind: "orcid", label: "ORCID", url: "https://orcid.org/0000" },
  ],
};

let root: Root;
let host: HTMLElement;
let tasks: ReturnType<typeof makeTasks>;
let current: Record<string, unknown>;
let loads: number;
let enrichError: ApiError | null;
let enrichPosts: number;
let ui: ReactNode;

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const button = (text: string) => [...host.querySelectorAll<HTMLElement>("button")].find((b) => b.textContent?.trim() === text);
const click = (el: Element | null | undefined) => act(async () => { el?.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const render = () => act(async () => root.render(<tasks.Provider>{ui}</tasks.Provider>));
const hrefs = () => [...host.querySelectorAll("a")].map((a) => a.getAttribute("href"));

beforeEach(() => {
  current = base;
  loads = 0;
  enrichError = null;
  enrichPosts = 0;
  tasks = makeTasks();
  ui = <ProfessorDetail id={5} onBack={() => undefined} />;
  apiJson.mockReset();
  apiJson.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/professors/5/enrich") {
      enrichPosts++;
      return enrichError ? Promise.reject(enrichError) : Promise.resolve({ job_id: "e1", status: "queued" });
    }
    if (path === "/professors/5" && !init) {
      loads++;
      return Promise.resolve(current);
    }
    if (path.startsWith("/facets/professors")) return Promise.resolve({ countries: [], universities: [{ value: "7", label: "UCL", count: 1 }], topics: [], accepting_statuses: [], positions: [] });
    if (path.startsWith("/vocab/options")) return Promise.resolve({});
    if (path === "/vocab") return Promise.resolve({ fields: [], countries: [], topics: [] });
    return Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 });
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

describe("ProfessorDetail", () => {
  it("shows header, contact buttons best first, how to reach, links, publications and keywords", async () => {
    await show();
    expect(host.querySelector("h1")?.textContent).toBe("Ada Lovelace");
    expect(host.textContent).toContain("UCL, United Kingdom");
    const contact = [...host.querySelectorAll('ul[aria-label="Contact"] a')].map((a) => a.textContent);
    expect(contact).toEqual(["ada@x.org", "Homepage", "ORCID"]);
    const reach = [...host.querySelectorAll("#reach-h + ol > li")].map((li) => li.textContent ?? "");
    expect(reach).toHaveLength(3);
    expect(reach[0]).toContain("short, personal email");
    expect(reach[1]).toContain("Read the page first");
    expect(host.textContent).toContain("Google Scholar");
    expect(host.textContent).toContain("Notes on the engine");
    expect(host.textContent).toContain("Taylor, 1843");
    expect(hrefs()).toContain("https://doi.org/10.1/abc");
    expect(host.textContent).toContain("engines");
    expect(host.querySelector('dl[aria-label="Metrics"]')?.textContent).toContain("1,200");
  });

  it("never renders javascript: urls as links", async () => {
    await show();
    expect(hrefs().some((h) => /^javascript:/i.test(h ?? ""))).toBe(false);
    expect(host.textContent).not.toContain("Evil lab");
    expect(host.textContent).not.toContain("Evil link");
    expect(host.textContent).toContain("Bad work");
    expect(host.innerHTML).not.toContain("javascript:");
  });

  it("explains what to do when there is no contact", async () => {
    current = { ...base, contact: [], links: [], has_contact: false };
    await show();
    expect(host.textContent).toContain("No public contact was found");
  });

  it("refreshes details: starts the job, follows it, reloads and shows warnings", async () => {
    await show();
    const first = loads;
    await click(button("Refresh details"));
    expect(enrichPosts).toBe(1);
    expect(button("Refreshing...")).toHaveProperty("disabled", true);
    current = { ...base, keywords: ["engines", "poetry"] };
    await act(async () => tasks.finish({ result: { fields: [], links: 1, emails: 0, recent_works: 2, keywords: 2, warnings: ["ORCID was slow"] } }));
    await flush();
    expect(loads).toBeGreaterThan(first);
    expect(host.textContent).toContain("Details refreshed");
    expect(host.textContent).toContain("ORCID was slow");
    expect(host.textContent).toContain("poetry");
  });

  it("explains a 422 from refresh", async () => {
    enrichError = new ApiError(422, "none");
    await show();
    await click(button("Refresh details"));
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("no OpenAlex or ORCID");
  });

  it("offers the outreach draft section", async () => {
    await show();
    await click(button("Write an email"));
    expect(host.textContent).toContain("Draft starter for Ada Lovelace");
  });
});
