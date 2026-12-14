import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const win = {
  minimize: vi.fn().mockResolvedValue(undefined),
  toggleMaximize: vi.fn().mockResolvedValue(undefined),
  close: vi.fn().mockResolvedValue(undefined),
  isMaximized: vi.fn().mockResolvedValue(true),
  onResized: vi.fn(),
};
vi.mock("@tauri-apps/api/window", () => ({ getCurrentWindow: () => win }));

import { closeWindow, isWindowMaximized, minimizeWindow, onWindowResized, toggleMaximizeWindow } from "./windowControls";

beforeEach(() => {
  vi.clearAllMocks();
  win.onResized.mockResolvedValue(vi.fn());
});
afterEach(() => {
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
});

describe("outside Tauri", () => {
  it("does nothing and never touches the window API", async () => {
    await minimizeWindow();
    await toggleMaximizeWindow();
    await closeWindow();
    expect(await isWindowMaximized()).toBe(false);
    onWindowResized(() => undefined)();
    expect(win.minimize).not.toHaveBeenCalled();
    expect(win.toggleMaximize).not.toHaveBeenCalled();
    expect(win.close).not.toHaveBeenCalled();
    expect(win.onResized).not.toHaveBeenCalled();
  });
});

describe("inside Tauri", () => {
  beforeEach(() => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
  });

  it("forwards the window commands", async () => {
    await minimizeWindow();
    await toggleMaximizeWindow();
    await closeWindow();
    expect(win.minimize).toHaveBeenCalledOnce();
    expect(win.toggleMaximize).toHaveBeenCalledOnce();
    expect(win.close).toHaveBeenCalledOnce();
    expect(await isWindowMaximized()).toBe(true);
  });

  it("subscribes to resize and unsubscribes", async () => {
    const unlisten = vi.fn();
    win.onResized.mockResolvedValue(unlisten);
    const cb = vi.fn();
    const off = onWindowResized(cb);
    expect(win.onResized).toHaveBeenCalledWith(cb);
    await Promise.resolve();
    await Promise.resolve();
    off();
    expect(unlisten).toHaveBeenCalledOnce();
  });
});
