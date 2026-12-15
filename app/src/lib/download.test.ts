import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

import { invoke } from "@tauri-apps/api/core";
import { resetConnection } from "./api";
import { baseName, downloadFromApi, filenameFromDisposition } from "./download";

describe("filenameFromDisposition", () => {
  it("reads quoted and plain names", () => {
    expect(filenameFromDisposition('attachment; filename="library.bib"', "x")).toBe("library.bib");
    expect(filenameFromDisposition("attachment; filename=a.csv", "x")).toBe("a.csv");
  });
  it("falls back when missing and strips paths", () => {
    expect(filenameFromDisposition(null, "fallback.csv")).toBe("fallback.csv");
    expect(filenameFromDisposition('attachment; filename="../../etc/passwd"', "x")).toBe("passwd");
    expect(filenameFromDisposition('attachment; filename=".."', "x")).toBe("x");
  });
});

describe("downloadFromApi", () => {
  beforeEach(() => {
    resetConnection();
    vi.mocked(invoke).mockResolvedValue({ state: "ready", port: 1234, token: "tok" });
    URL.createObjectURL = vi.fn(() => "blob:fake");
    URL.revokeObjectURL = vi.fn();
  });

  it("fetches with the token and clicks a download anchor", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("a,b", { headers: { "Content-Disposition": 'attachment; filename="apps.csv"' } }));
    vi.stubGlobal("fetch", fetchMock);
    const clicked: { download: string; href: string }[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push({ download: this.download, href: this.href });
    });
    const name = await downloadFromApi("/export/applications.csv", "fallback.csv");
    expect(name).toEqual({ name: "apps.csv" });
    expect(new Headers((fetchMock.mock.calls[0][1] as RequestInit).headers).get("Authorization")).toBe("Bearer tok");
    expect(clicked).toEqual([{ download: "apps.csv", href: "blob:fake" }]);
    click.mockRestore();
  });

  it("saves through save_download in the desktop app and returns the path", async () => {
    vi.mocked(invoke).mockImplementation(async (cmd: string) =>
      cmd === "save_download" ? "/Users/me/Downloads/apps (1).csv" : { state: "ready", port: 1234, token: "tok" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("a,b", { headers: { "Content-Disposition": 'attachment; filename="apps.csv"' } })));
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click");
    try {
      const saved = await downloadFromApi("/export/applications.csv", "fallback.csv");
      expect(saved).toEqual({ name: "apps (1).csv", path: "/Users/me/Downloads/apps (1).csv" });
      expect(invoke).toHaveBeenCalledWith("save_download", { filename: "apps.csv", bytes: [97, 44, 98] });
      expect(click).not.toHaveBeenCalled();
    } finally {
      delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
      click.mockRestore();
    }
  });

  it("baseName handles both separators", () => {
    expect(baseName("C:\\Users\\me\\a.csv")).toBe("a.csv");
    expect(baseName("/x/y/b.csv")).toBe("b.csv");
  });

  it("throws on an error status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("no", { status: 500 })));
    await expect(downloadFromApi("/x", "f")).rejects.toThrow(/HTTP 500/);
  });
});
