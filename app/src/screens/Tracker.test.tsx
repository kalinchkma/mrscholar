import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { toIsoDate } from "../lib/format";
import type { Application, Opportunity } from "../lib/types";

const apiJson = vi.fn();
const apiFetch = vi.fn();
vi.mock("../lib/api", async (orig) => ({
  ...(await orig<typeof import("../lib/api")>()),
  apiJson: (...a: unknown[]) => apiJson(...a),
  apiFetch: (...a: unknown[]) => apiFetch(...a),
}));

import { Tracker } from "./Tracker";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const inDays = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return toIsoDate(d);
};
const opp = (id: number, days: number | null) =>
  ({
    id, title: `Grant ${id}`, type: "scholarship", status: "active", verification: "verified", country: "DE", university_name: "TU Berlin",
    funding_type: "full", app_fee_amount: 0, fee_waiver: false, match: null,
    deadlines: days === null ? [] : [{ id, date: inDays(days), is_rolling: false, note: null, round: null }],
  }) as unknown as Opportunity;
const app = (id: number, opportunity_id: number, stage: Application["stage"], extra: Partial<Application> = {}) =>
  ({ id, opportunity_id, stage, notes: null, steps: [], documents: [], created_at: "", updated_at: "", ...extra }) as Application;

let root: Root;
let host: HTMLElement;
let apps: Application[];
let opps: Opportunity[];
let patches: { path: string; body: unknown }[];
let posts: number[];
let deletes: string[];
let searchOpps: Opportunity[];
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const byText = (sel: string, text: string, scope: ParentNode = document.body) => [...scope.querySelectorAll<HTMLElement>(sel)].find((e) => e.textContent?.trim() === text);
const click = (el: Element | null | undefined) => act(async () => { el?.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const check = (label: string) => click(document.body.querySelector(`[aria-label="${label}"]`));

async function show() {
  await act(async () => root.render(<Tracker onOpen={() => undefined} />));
  await flush();
}

beforeEach(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  apps = [
    app(1, 11, "interested", { notes: "Ask Prof X for a letter" }),
    app(2, 12, "interested", { steps: [{ title: "Write SOP", done: false, due: null }] }),
    app(3, 13, "preparing"),
  ];
  opps = [opp(11, 3), opp(12, 40), opp(13, null), opp(14, 5), opp(15, 9)];
  searchOpps = [opp(11, 3), opp(14, 5), opp(15, 9)];
  patches = [];
  posts = [];
  deletes = [];
  apiJson.mockReset();
  apiFetch.mockReset();
  apiFetch.mockImplementation((path: string) => {
    deletes.push(path);
    return Promise.resolve({ ok: true, status: 204 });
  });
  apiJson.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      patches.push({ path, body: JSON.parse(String(init.body)) });
      return Promise.resolve({});
    }
    if (init?.method === "POST") {
      posts.push(JSON.parse(String(init.body)).opportunity_id);
      return Promise.resolve({});
    }
    if (path.startsWith("/applications")) return Promise.resolve({ items: apps, total: apps.length, limit: 200, offset: 0 });
    if (path.includes("limit=30")) return Promise.resolve({ items: searchOpps, total: searchOpps.length, limit: 30, offset: 0 });
    if (path.startsWith("/opportunities")) return Promise.resolve({ items: opps, total: opps.length, limit: 200, offset: 0 });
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

describe("Tracker", () => {
  it("groups by stage with counts and shows deadline urgency, next step and notes", async () => {
    await show();
    const interested = host.querySelector('section[aria-label="Interested"]')!;
    expect(interested.textContent).toContain("Grant 11");
    expect(interested.textContent).toContain("Grant 12");
    expect(host.querySelector('section[aria-label="Preparing"]')?.textContent).toContain("Grant 13");
    const strip = host.querySelector('[aria-label="Filter by stage"]')!;
    expect(strip.textContent).toContain("All3");
    expect(strip.textContent).toContain("Interested2");
    expect(interested.textContent).toContain("Next: Write SOP");
    expect(interested.textContent).toContain("Ask Prof X for a letter");
    expect(interested.textContent).toContain("(3 d)");
    // Soonest deadline first inside a stage.
    expect(interested.textContent!.indexOf("Grant 11")).toBeLessThan(interested.textContent!.indexOf("Grant 12"));
  });

  it("filters by stage", async () => {
    await show();
    await click(byText("button", "Preparing1", host));
    expect(host.querySelector('section[aria-label="Interested"]')).toBeNull();
    expect(host.querySelector('section[aria-label="Preparing"]')).toBeTruthy();
  });

  it("changes the stage of the selected applications in bulk", async () => {
    await show();
    await check("Select Grant 11");
    await check("Select Grant 12");
    expect(host.textContent).toContain("2 selected");
    await click(byText("button", "Submitted", document.body.querySelector('[aria-label="Move selected to"]')!));
    await flush();
    expect(patches).toEqual([
      { path: "/applications/1", body: { stage: "submitted" } },
      { path: "/applications/2", body: { stage: "submitted" } },
    ]);
    expect(host.querySelector("[role=status]")?.textContent).toBe("2 moved to Submitted");
    expect(host.textContent).not.toContain("selected");
  });

  it("asks before removing the selected applications, then removes them", async () => {
    await show();
    await check("Select all in Interested");
    await click(byText("button", "Remove selected (2)", host));
    expect(document.body.textContent).toContain("Remove 2 from tracker?");
    expect(deletes).toEqual([]);
    await click(byText("button", "Cancel"));
    expect(deletes).toEqual([]);
    await click(byText("button", "Remove selected (2)", host));
    await click(byText("button", "Remove"));
    await flush();
    expect(deletes.sort()).toEqual(["/applications/1", "/applications/2"]);
    expect(host.querySelector("[role=status]")?.textContent).toBe("2 removed");
  });

  it("reports a partial failure when changing stages", async () => {
    apiJson.mockImplementationOnce(() => Promise.resolve({ items: apps, total: 3 })).mockImplementationOnce(() => Promise.resolve({ items: opps, total: 5 }));
    await show();
    apiJson.mockImplementation((path: string, init?: RequestInit) =>
      init?.method === "PATCH" ? (path.endsWith("/2") ? Promise.reject(new Error("no")) : Promise.resolve({})) : Promise.resolve({ items: apps, total: 3 }));
    await check("Select Grant 11");
    await check("Select Grant 12");
    await click(byText("button", "Interview", document.body.querySelector('[aria-label="Move selected to"]')!));
    await flush();
    expect(host.querySelector("[role=alert]")?.textContent).toContain("1 moved to Interview, 1 failed");
    expect(host.textContent).toContain("1 selected");
  });

  it("adds several opportunities from the search dialog", async () => {
    await show();
    await click(byText("button", "Add opportunities", host));
    await flush();
    const dialog = document.body.querySelector('[role="dialog"]')!;
    expect(dialog.textContent).toContain("Grant 14");
    // Already tracked: no select box, badge instead.
    expect(dialog.querySelector('[aria-label="Select Grant 11"]')).toBeNull();
    expect(dialog.textContent).toContain("Tracked");
    await check("Select Grant 14");
    await check("Select Grant 15");
    await click(byText("button", "Add selected (2)", dialog));
    await flush();
    expect(posts.sort()).toEqual([14, 15]);
    expect(dialog.querySelector("[role=status]")?.textContent).toBe("2 added");
  });

  it("shows the empty state with an add button", async () => {
    apps = [];
    await show();
    expect(host.textContent).toContain("You are not tracking any application yet");
    expect(byText("button", "Add opportunities", host)).toBeTruthy();
  });

  it("shows an error with retry when the tracker cannot load", async () => {
    apiJson.mockImplementation(() => Promise.reject(new Error("backend down")));
    await show();
    expect(host.textContent).toContain("backend down");
    expect(byText("button", "Try again", host)).toBeTruthy();
  });
});
