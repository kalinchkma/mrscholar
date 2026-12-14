import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("./api", async (orig) => ({ ...(await orig<typeof import("./api")>()), apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { errorMessage, failedSourcesNote, pollInterval, relativeTime, runBootstrap, statusLabel, statusTone, type AutomationStatus } from "./automation";

const now = new Date("2026-12-14T12:00:00Z");
const ago = (s: number) => new Date(now.getTime() - s * 1000).toISOString();
const kind = { last_started: null, last_finished: null, status: "ok" as const, found: 0, added: 0, error_type: null };
const status = (running: AutomationStatus["running"]): AutomationStatus => ({
  kinds: { feeds: kind, universities: kind, professors: kind, trends: kind },
  counts: { opportunities: 0, sources_auto: 0, professors: 0, trend_topics: 0 },
  running,
  discovery: { scope: "all", batch_size: 15, universities_total: 0, universities_checked: 0, pages_found: 0 },
});

describe("relativeTime", () => {
  it("formats ranges", () => {
    expect(relativeTime(null, now)).toBe("never");
    expect(relativeTime("garbage", now)).toBe("never");
    expect(relativeTime(ago(10), now)).toBe("just now");
    expect(relativeTime(ago(60), now)).toBe("1 minute ago");
    expect(relativeTime(ago(300), now)).toBe("5 minutes ago");
    expect(relativeTime(ago(7200), now)).toBe("2 hours ago");
    expect(relativeTime(ago(86400 * 3), now)).toBe("3 days ago");
  });
  it("treats future times as just now", () => {
    expect(relativeTime(ago(-500), now)).toBe("just now");
  });
});

describe("labels", () => {
  it("maps known and unknown values", () => {
    expect(statusLabel("ok")).toBe("Up to date");
    expect(statusLabel("weird")).toBe("Unknown");
    expect(statusTone("failed")).toBe("bad");
    expect(statusTone("running")).toBe("gold");
    expect(statusTone("never")).toBe("plain");
  });
  it("gives friendly error messages without echoing input", () => {
    expect(errorMessage(null)).toBeNull();
    expect(errorMessage("budget_exhausted")).toMatch(/Settings/);
    expect(errorMessage("<script>x</script>")).not.toContain("script");
  });
});

describe("pollInterval", () => {
  it("is fast only while something runs", () => {
    expect(pollInterval(undefined)).toBe(60_000);
    expect(pollInterval(status([]))).toBe(60_000);
    expect(pollInterval(status(["feeds"]))).toBe(5_000);
  });
});

describe("runBootstrap", () => {
  beforeEach(() => apiFetch.mockReset());
  it("returns started and skipped", async () => {
    apiFetch.mockResolvedValue(new Response(JSON.stringify({ started: ["feeds"], skipped: ["trends"] }), { status: 202 }));
    expect(await runBootstrap()).toEqual({ started: ["feeds"], skipped: ["trends"] });
    expect(apiFetch.mock.calls[0][1]).toMatchObject({ method: "POST" });
  });
  it("throws on failure", async () => {
    apiFetch.mockResolvedValue(new Response(null, { status: 500 }));
    await expect(runBootstrap()).rejects.toThrow(/500/);
  });
});

describe("failedSourcesNote", () => {
  it("names the failed source and skips working ones", () => {
    const note = failedSourcesNote([
      { name: "EU Funding & Tenders", status: "ok", error_type: null },
      { name: "EURAXESS", status: "failed", error_type: "blocked" },
    ]);
    expect(note).toContain("EURAXESS:");
    expect(note).not.toContain("EU Funding");
    expect(failedSourcesNote([{ name: "A", status: "ok", error_type: null }])).toBeNull();
    expect(failedSourcesNote(undefined)).toBeNull();
  });
});
