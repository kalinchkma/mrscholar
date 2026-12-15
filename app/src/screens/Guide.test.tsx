import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { ALL_GUIDES } from "../lib/guides";
import GuideScreen from "./Guide";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let host: HTMLElement;
const click = (el: Element | null | undefined) => act(async () => { el?.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const type = (el: HTMLInputElement, value: string) =>
  act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
const sectionButton = (title: string) => [...host.querySelectorAll<HTMLButtonElement>("h3 button")].find((b) => b.textContent?.includes(title));

beforeEach(async () => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root.render(<GuideScreen />));
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

describe("Guide", () => {
  it("starts each article with an In short box", () => {
    const box = host.querySelector('aside[aria-label="In short"]');
    expect(box?.textContent).toContain("In short");
    expect(box?.textContent).toContain(ALL_GUIDES[0].summary);
  });

  it("uses one h1, an h2 article title and h3 sections", () => {
    expect(host.querySelectorAll("h1")).toHaveLength(1);
    expect(host.querySelectorAll("article h2")).toHaveLength(1);
    expect(host.querySelectorAll("article h3").length).toBeGreaterThan(1);
  });

  it("turns numbered steps into a checklist that feeds the progress", async () => {
    const steps = host.querySelector('ol[aria-label="Steps"]')!;
    const boxes = steps.querySelectorAll('[role="checkbox"]');
    expect(boxes.length).toBeGreaterThan(2);
    const before = host.querySelector('[aria-label="Checklist progress"]')?.textContent ?? "";
    await click(boxes[0]);
    expect(steps.querySelector('[role="checkbox"]')?.getAttribute("aria-checked")).toBe("true");
    expect(host.querySelector('[aria-label="Checklist progress"]')?.textContent).not.toBe(before);
  });

  it("folds detail sections by default and opens them on click", async () => {
    const tips = sectionButton("Tips")!;
    expect(tips.getAttribute("aria-expanded")).toBe("false");
    expect(host.querySelector(`#${tips.getAttribute("aria-controls")}`)).toBeNull();
    expect(sectionButton("Steps")!.getAttribute("aria-expanded")).toBe("true");
    await click(tips);
    expect(tips.getAttribute("aria-expanded")).toBe("true");
    const firstTip = /## Tips\s+- (.+)/.exec(ALL_GUIDES[0].body)![1].replace(/[*`]/g, "");
    expect(host.querySelector(`#${tips.getAttribute("aria-controls")}`)?.textContent).toContain(firstTip.slice(0, 30));
    await click(tips);
    expect(tips.getAttribute("aria-expanded")).toBe("false");
  });

  it("expands and collapses all sections", async () => {
    await click([...host.querySelectorAll("button")].find((b) => b.textContent === "Expand all sections"));
    expect([...host.querySelectorAll("h3 button")].every((b) => b.getAttribute("aria-expanded") === "true")).toBe(true);
    await click([...host.querySelectorAll("button")].find((b) => b.textContent === "Collapse all sections"));
    expect([...host.querySelectorAll("h3 button")].every((b) => b.getAttribute("aria-expanded") === "false")).toBe(true);
  });

  it("searches the guides and lists only the matches", async () => {
    const input = host.querySelector<HTMLInputElement>('input[aria-label="Search guides"]')!;
    const all = host.querySelectorAll('nav[aria-label="Guide contents"] ul > li > button').length;
    await type(input, "plagiarism");
    const nav = host.querySelector('nav[aria-label="Guide contents"]')!;
    const hits = nav.querySelectorAll("ul > li > button");
    expect(hits.length).toBeGreaterThan(0);
    expect(hits.length).toBeLessThan(all);
    expect(nav.querySelector("[role=status]")?.textContent).toMatch(/guides? match/);
    await type(input, "qqqzzzxxx");
    expect(nav.querySelector("[role=status]")?.textContent).toContain("No guides match");
    expect(nav.querySelectorAll("ul > li > button")).toHaveLength(0);
  });
});
