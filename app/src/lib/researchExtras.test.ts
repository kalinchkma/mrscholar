import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { formatBytes, growthLabel, pdfErrorMessage, sourceNotes, sourceOptions, trendBars, trendRefreshMessage, unavailableSources, withSource } from "./researchExtras";
import type { Trend } from "./types-research";

const t = (id: string, growth: number | null, works = 10): Trend => ({ field_id: "1", topic_id: id, topic_name: `T${id}`, year: 2025, works_count: works, growth });

describe("source helpers", () => {
  it("defaults to all and hides unavailable sources", () => {
    const infos = [{ id: "openalex", available: true }, { id: "core", available: false }, { id: "arxiv", available: true }];
    expect(sourceOptions(infos).map((o) => o.value)).toEqual(["all", "openalex", "arxiv"]);
    expect(unavailableSources(infos)).toEqual(["CORE"]);
    expect(sourceOptions(undefined).map((o) => o.value)).toEqual(["all", "openalex", "semantic_scholar", "arxiv"]);
  });
  it("adds source and author, dropping an empty q", () => {
    expect(withSource({ q: "x" }, "arxiv")).toEqual({ q: "x", source: "arxiv" });
    expect(withSource({ q: " " }, "all", " Ada ")).toEqual({ source: "all", author: "Ada" });
  });
  it("explains sources that did not answer", () => {
    expect(sourceNotes({ openalex: { status: "ok", count: 1 }, core: { status: "skipped", count: 0, message: "no key" }, arxiv: { status: "error", count: 0 } })).toEqual(["CORE: no key", "arXiv: no answer"]);
    expect(sourceNotes(undefined)).toEqual([]);
  });
});

describe("trendBars", () => {
  it("sorts by growth, scales to the largest and skips unknown growth", () => {
    const bars = trendBars([t("a", 0.5), t("b", null), t("c", 1), t("d", -0.2), t("e", 0.001)]);
    expect(bars.map((b) => b.name)).toEqual(["Tc", "Ta", "Te", "Td"]);
    expect(bars.map((b) => b.pct)).toEqual([100, 50, 3, 0]);
    expect(bars[0].label).toBe("+100%");
  });
  it("handles empty input and limit", () => {
    expect(trendBars([])).toEqual([]);
    expect(trendBars([t("a", 1), t("b", 2)], 1)).toHaveLength(1);
    expect(trendBars([t("a", 0)])[0].pct).toBe(0);
  });
  it("formats growth", () => {
    expect(growthLabel(0.256)).toBe("+26%");
    expect(growthLabel(-0.5)).toBe("-50%");
  });
});

describe("pdf and refresh messages", () => {
  it("maps pdf errors", () => {
    expect(pdfErrorMessage(new ApiError(422, "x"))).toMatch(/No open-access/);
    expect(pdfErrorMessage(new ApiError(413, "x"))).toMatch(/too large/);
    expect(pdfErrorMessage(new ApiError(502, "x"))).toMatch(/could not be downloaded/);
    expect(pdfErrorMessage(new Error("boom"))).toBe("boom");
  });
  it("formats sizes", () => {
    expect(formatBytes(500)).toBe("500 B");
    expect(formatBytes(2048)).toBe("2 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });
  it("summarises refresh runs", () => {
    expect(trendRefreshMessage({ status: "ok", found: 1, added: 0, error: null })).toBe("Found 1 topic, 0 new.");
    expect(trendRefreshMessage({ status: "error", found: 0, added: 0, error: "down" })).toBe("Refresh failed: down");
    expect(trendRefreshMessage({ status: "partial", found: 5, added: 2, error: null })).toMatch(/Stopped early/);
  });
});
