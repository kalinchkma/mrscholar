import { afterEach, describe, expect, it, vi } from "vitest";
import { scrollIntoPane, scrollPaneOf } from "./scrollPane";

function rect(top: number): DOMRect {
  return { top, bottom: top, left: 0, right: 0, width: 0, height: 0, x: 0, y: top, toJSON: () => ({}) } as DOMRect;
}

function tree() {
  const shell = document.createElement("div");
  shell.style.overflow = "hidden";
  const pane = document.createElement("main");
  pane.style.overflowY = "auto";
  const wrap = document.createElement("div");
  const target = document.createElement("section");
  wrap.appendChild(target);
  pane.appendChild(wrap);
  shell.appendChild(pane);
  document.body.appendChild(shell);
  return { shell, pane, target };
}

afterEach(() => {
  document.body.innerHTML = "";
});

describe("scrollPaneOf", () => {
  it("finds the nearest auto/scroll ancestor and skips overflow hidden", () => {
    const { pane, target } = tree();
    expect(scrollPaneOf(target)).toBe(pane);
  });

  it("returns null when nothing scrolls", () => {
    const el = document.createElement("span");
    document.body.appendChild(el);
    expect(scrollPaneOf(el)).toBeNull();
  });
});

describe("scrollIntoPane", () => {
  it("scrolls only the pane, never the overflow-hidden shell", () => {
    const { shell, pane, target } = tree();
    pane.scrollTop = 100;
    pane.getBoundingClientRect = () => rect(40);
    target.getBoundingClientRect = () => rect(340);
    const paneScroll = vi.fn();
    const shellScroll = vi.fn();
    pane.scrollTo = paneScroll as typeof pane.scrollTo;
    shell.scrollTo = shellScroll as typeof shell.scrollTo;
    target.scrollIntoView = vi.fn();

    expect(scrollIntoPane(target, { offset: 16 })).toBe(true);
    expect(paneScroll).toHaveBeenCalledWith({ top: 384, behavior: "smooth" });
    expect(shellScroll).not.toHaveBeenCalled();
    expect(target.scrollIntoView).not.toHaveBeenCalled();
  });

  it("never scrolls above zero", () => {
    const { pane, target } = tree();
    pane.getBoundingClientRect = () => rect(200);
    target.getBoundingClientRect = () => rect(100);
    const paneScroll = vi.fn();
    pane.scrollTo = paneScroll as typeof pane.scrollTo;
    scrollIntoPane(target, { smooth: false });
    expect(paneScroll).toHaveBeenCalledWith({ top: 0, behavior: "auto" });
  });
});
