import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiJson = vi.fn();
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), apiJson: (...a: unknown[]) => apiJson(...a) }));
vi.mock("../lib/vocab", async (orig) => ({
  ...(await orig<typeof import("../lib/vocab")>()),
  loadVocab: () => Promise.resolve({ countries: [{ code: "DE", name: "Germany" }, { code: "CA", name: "Canada" }, { code: "EG", name: "Egypt" }], fields: [], topics: [], opportunity_types: [] }),
}));

import { ProfileScreen } from "./Profile";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const profile = { cgpa: null, cgpa_scale: null, degree: null, experience_notes: null, experience_years: null, nationality: "Egypt", nationalities: ["Egypt", "Canada"], start_year: null, tests: {}, updated_at: "2026-01-01T00:00:00Z" };

let root: Root;
let host: HTMLElement;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const chips = () => [...host.querySelectorAll('ul[aria-label="Nationalities: selected"] li')].map((li) => li.textContent);

beforeEach(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  Element.prototype.scrollIntoView ??= () => undefined;
  apiJson.mockReset();
  apiJson.mockImplementation((path: string) => {
    if (path === "/profile") return Promise.resolve(profile);
    if (path.startsWith("/interest-profiles")) return Promise.resolve({ items: [], total: 0 });
    if (path === "/vocab/options") return Promise.resolve({ degree_levels: [], english_tests: ["IELTS"] });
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

describe("Profile nationalities", () => {
  it("loads the full list, edits it and saves every entry", async () => {
    act(() => root.render(<ProfileScreen onInterestChanged={() => undefined} />));
    await flush();
    await flush();
    expect(chips()).toEqual(["Egypt", "Canada"]);

    const trigger = host.querySelector<HTMLButtonElement>('button[role="combobox"]')!;
    await act(async () => trigger.click());
    const item = [...document.querySelectorAll<HTMLElement>("[cmdk-item]")].find((e) => e.textContent === "Germany")!;
    await act(async () => item.click());
    expect(chips()).toEqual(["Egypt", "Canada", "Germany"]);

    await act(async () => host.querySelector<HTMLButtonElement>('button[aria-label="Remove Egypt"]')!.click());
    expect(chips()).toEqual(["Canada", "Germany"]);

    const form = [...host.querySelectorAll("form")][0];
    await act(async () => form.requestSubmit());
    const put = apiJson.mock.calls.find((c) => c[0] === "/profile" && c[1]?.method === "PUT")!;
    expect(JSON.parse(put[1].body)).toMatchObject({ nationality: "Canada", nationalities: ["Canada", "Germany"] });
  });
});
