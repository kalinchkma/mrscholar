import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

import { invoke } from "@tauri-apps/api/core";
import { resetConnection } from "./api";
import { downloadFromApi, filenameFromDisposition } from "./download";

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
    expect(name).toBe("apps.csv");
    expect(new Headers((fetchMock.mock.calls[0][1] as RequestInit).headers).get("Authorization")).toBe("Bearer tok");
    expect(clicked).toEqual([{ download: "apps.csv", href: "blob:fake" }]);
    click.mockRestore();
  });

  it("throws on an error status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("no", { status: 500 })));
    await expect(downloadFromApi("/x", "f")).rejects.toThrow(/HTTP 500/);
  });
});
