import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";

const win = vi.hoisted(() => ({
  minimize: vi.fn().mockResolvedValue(undefined),
  toggleMaximize: vi.fn().mockResolvedValue(undefined),
  close: vi.fn().mockResolvedValue(undefined),
  isMaximized: vi.fn().mockResolvedValue(false),
  resized: undefined as undefined | (() => void),
  onResized: vi.fn(),
}));
win.onResized.mockImplementation(async (cb: () => void) => {
  win.resized = cb;
  return () => undefined;
});
vi.mock("@tauri-apps/api/window", () => ({ getCurrentWindow: () => win }));

import { TitleBar } from "./TitleBar";

const UA = {
  win: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
  linux: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
  mac: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15",
};

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let host: HTMLElement;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const btn = (name: string) => host.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`);
const buttons = () => host.querySelectorAll("button");
const bar = () => host.querySelector("header") as HTMLElement;
const click = (el: Element | null) => act(async () => { el?.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
async function show() {
  await act(async () => root.render(<TitleBar />));
  await flush();
}

function setup(ua: string, tauri = true) {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(ua);
  if (tauri) (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
}

beforeEach(() => {
  vi.clearAllMocks();
  win.isMaximized.mockResolvedValue(false);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
  vi.restoreAllMocks();
});

describe("TitleBar", () => {
  it("draws windows controls and calls the window API", async () => {
    setup(UA.win);
    await show();
    await click(btn("Minimise"));
    await click(btn("Maximise"));
    await click(btn("Close"));
    expect(win.minimize).toHaveBeenCalledTimes(1);
    expect(win.toggleMaximize).toHaveBeenCalledTimes(1);
    expect(win.close).toHaveBeenCalledTimes(1);
    expect(btn("Close")?.className).toContain("w-[46px]");
  });

  it("draws round linux controls", async () => {
    setup(UA.linux);
    await show();
    expect(buttons()).toHaveLength(3);
    expect(btn("Close")?.className).toContain("rounded-full");
  });

  it("draws no controls on mac, only the traffic light padding", async () => {
    setup(UA.mac);
    await show();
    expect(buttons()).toHaveLength(0);
    expect(bar().className).toContain("pl-[78px]");
  });

  it("draws no controls outside Tauri", async () => {
    setup(UA.win, false);
    await show();
    expect(buttons()).toHaveLength(0);
  });

  it("switches the maximise icon label with the window state", async () => {
    setup(UA.win);
    win.isMaximized.mockResolvedValue(true);
    await show();
    expect(btn("Restore")).not.toBeNull();
    win.isMaximized.mockResolvedValue(false);
    await act(async () => win.resized?.());
    await flush();
    expect(btn("Maximise")).not.toBeNull();
  });

  it("double-click on the bar toggles maximise", async () => {
    setup(UA.linux);
    await show();
    await act(async () => bar().dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
    expect(win.toggleMaximize).toHaveBeenCalled();
  });
});
