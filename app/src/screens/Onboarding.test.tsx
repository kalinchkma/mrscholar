import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiJson = vi.fn();
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), apiJson: (...a: unknown[]) => apiJson(...a) }));
vi.mock("../lib/vocab", async (orig) => ({
  ...(await orig<typeof import("../lib/vocab")>()),
  loadVocab: () => Promise.resolve({ countries: [{ code: "DE", name: "Germany" }, { code: "CA", name: "Canada" }, { code: "EG", name: "Egypt" }], fields: [], topics: [], opportunity_types: [] }),
}));

import { Onboarding } from "./Onboarding";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let host: HTMLElement;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const chips = () => [...host.querySelectorAll('ul[aria-label="Nationalities: selected"] li')].map((li) => li.textContent);

beforeEach(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  Element.prototype.scrollIntoView ??= () => undefined;
  apiJson.mockReset();
  apiJson.mockImplementation((path: string) => {
    if (path === "/profile") return Promise.resolve({ nationality: null, nationalities: [], degree: null });
    if (path === "/vocab/options") return Promise.resolve({ degree_levels: [] });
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

describe("Onboarding nationalities", () => {
  it("selects several nationalities with the multi select", async () => {
    act(() => root.render(<Onboarding onDone={() => undefined} />));
    await flush();
    await flush();
    for (const name of ["Egypt", "Germany"]) {
      const trigger = host.querySelectorAll<HTMLButtonElement>('button[role="combobox"]')[1];
      if (trigger.getAttribute("aria-expanded") !== "true") await act(async () => trigger.click());
      const item = [...document.querySelectorAll<HTMLElement>("[cmdk-item]")].find((e) => e.textContent === name)!;
      await act(async () => item.click());
    }
    expect(chips()).toEqual(["Egypt", "Germany"]);
  });
});
