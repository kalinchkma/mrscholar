import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { EMPTY_SEARCH } from "./research";
import {
  EMPTY_LOCAL, formatBytes, growthLabel, isPaperSearch, localFilterError, localPapersPath, pdfErrorMessage, restoreSearch, savedSearchBody, savedSearchName,
  sourceNotes, sourceOptions, topicSearchPreset, trendBars, trendRefreshMessage, trendStatusText, unavailableSources, withSource,
} from "./researchExtras";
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

describe("trend status text", () => {
  const now = new Date("2026-02-01T00:00:00Z");
  it("explains a first run that has not happened", () => {
    expect(trendStatusText(undefined, now)).toMatch(/^Never refreshed .* about 12 min after app start$/);
    expect(trendStatusText({ last_run_at: null, last_status: null, next_run_at: null, running: false }, now)).toMatch(/^Never refreshed/);
  });
  it("shows the last and next run, or that the next one is due", () => {
    const s = { last_run_at: "2026-01-01T12:00:00Z", last_status: "ok", next_run_at: "2026-03-01T12:00:00Z", running: false };
    expect(trendStatusText(s, now)).toMatch(/^Last refreshed .* · next automatic run /);
    expect(trendStatusText({ ...s, next_run_at: "2026-01-08T12:00:00Z" }, now)).toMatch(/next automatic run is due$/);
  });
});

describe("topic search preset", () => {
  it("keeps only a numeric field id and caps the topic", () => {
    expect(topicSearchPreset("  Deep learning ", "17")).toEqual({ q: "Deep learning", field_ids: ["17"] });
    expect(topicSearchPreset("x", "bad").field_ids).toEqual([]);
    expect(topicSearchPreset("a".repeat(400), "1").q).toHaveLength(300);
  });
});

describe("local papers path", () => {
  it("leaves out empty and invalid filters", () => {
    expect(localPapersPath(EMPTY_LOCAL)).toBe("/library/local-papers?limit=25&offset=0");
    expect(localPapersPath({ q: " a b ", professor: " Ada ", yearFrom: "2020", yearTo: "20x", offset: 50 })).toBe("/library/local-papers?limit=25&offset=50&q=a+b&professor=Ada&year_from=2020");
  });
  it("caps the text lengths the backend allows", () => {
    const p = new URLSearchParams(localPapersPath({ ...EMPTY_LOCAL, q: "q".repeat(500), professor: "p".repeat(500) }).split("?")[1]);
    expect(p.get("q")).toHaveLength(200);
    expect(p.get("professor")).toHaveLength(100);
  });
  it("validates years", () => {
    expect(localFilterError(EMPTY_LOCAL)).toBeNull();
    expect(localFilterError({ ...EMPTY_LOCAL, yearFrom: "1499" })).toMatch(/1500/);
    expect(localFilterError({ ...EMPTY_LOCAL, yearTo: "abc" })).toMatch(/four digits/);
    expect(localFilterError({ ...EMPTY_LOCAL, yearFrom: "2024", yearTo: "2020" })).toMatch(/after/);
  });
});

describe("saved paper searches", () => {
  const st = { form: { ...EMPTY_SEARCH, q: " graphs ", year_from: "2020", open_access: true, field_ids: ["17"] }, author: " Ada ", source: "arxiv" as const };
  it("builds a tagged body without paging fields and restores it", () => {
    const body = savedSearchBody(st);
    expect(body.name).toBe("graphs");
    expect(body.query).toMatchObject({ kind: "papers", q: "graphs", year_from: 2020, open_access: true, field_ids: ["17"], author: "Ada", source: "arxiv" });
    expect(body.query).not.toHaveProperty("page");
    expect(body.query).not.toHaveProperty("limit");
    const back = restoreSearch({ id: 1, name: "n", notify: false, query: body.query });
    expect(back.form).toMatchObject({ q: "graphs", year_from: "2020", open_access: true, field_ids: ["17"] });
    expect(back.author).toBe("Ada");
    expect(back.source).toBe("arxiv");
  });
  it("names an author-only search and tolerates malformed queries", () => {
    expect(savedSearchName({ ...st, form: EMPTY_SEARCH })).toBe("Author: Ada");
    expect(savedSearchName({ ...st, form: { ...EMPTY_SEARCH, q: "x".repeat(100) } })).toHaveLength(60);
    const r = restoreSearch({ id: 1, name: "n", notify: false, query: { kind: "papers", source: "evil", sort: 5, field_ids: ["bad", 3, "9"], year_from: { a: 1 } } });
    expect(r.source).toBe("all");
    expect(r.form).toMatchObject({ sort: "relevance", field_ids: ["9"], year_from: "" });
  });
  it("tells paper searches from other saved searches", () => {
    expect(isPaperSearch({ id: 1, name: "a", notify: false, query: { kind: "papers" } })).toBe(true);
    expect(isPaperSearch({ id: 2, name: "b", notify: false, query: { country: "UK" } })).toBe(false);
  });
});
