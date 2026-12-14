import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const openUrl = vi.fn();
vi.mock("@tauri-apps/plugin-opener", () => ({ openUrl: (...a: unknown[]) => openUrl(...a) }));

import { openExternal, safeOpenableUrl } from "./safeLink";

const BAD = ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "file:///etc/passwd", "data:text/html,<b>x", "ftp://x.org", "", "//evil.example"];

describe("safeOpenableUrl", () => {
  it("allows http, https and mailto", () => {
    expect(safeOpenableUrl("https://a.org")).toBe("https://a.org/");
    expect(safeOpenableUrl("mailto:a@b.org?subject=Hi")).toBe("mailto:a@b.org?subject=Hi");
  });
  it.each(BAD)("rejects %j", (u) => expect(safeOpenableUrl(u)).toBeNull());
});

describe("openExternal", () => {
  beforeEach(() => {
    openUrl.mockReset();
    vi.spyOn(window, "open").mockReturnValue(null);
  });
  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
    vi.restoreAllMocks();
  });

  it("uses the opener plugin inside Tauri", async () => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    expect(await openExternal("https://a.org")).toBe(true);
    expect(openUrl).toHaveBeenCalledWith("https://a.org/");
    expect(window.open).not.toHaveBeenCalled();
  });
  it("falls back to window.open outside Tauri", async () => {
    expect(await openExternal("mailto:a@b.org")).toBe(true);
    expect(window.open).toHaveBeenCalledWith("mailto:a@b.org", "_blank", "noopener,noreferrer");
    expect(openUrl).not.toHaveBeenCalled();
  });
  it.each(BAD)("refuses %j on the opener path", async (u) => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    expect(await openExternal(u)).toBe(false);
    expect(openUrl).not.toHaveBeenCalled();
    expect(window.open).not.toHaveBeenCalled();
  });
});
