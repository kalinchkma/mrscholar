import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import {
  buildSaveBody, buildSearchBody, buildSimilarBody, citationExportPath, EMPTY_SEARCH, refStatus,
  restoreErrorMessage, researchErrorMessage, searchFormError, similarFormError,
} from "./research";

describe("research request builders", () => {
  it("builds a search body without empty filters", () => {
    expect(buildSearchBody({ ...EMPTY_SEARCH, q: " graph neural nets " })).toEqual({ q: "graph neural nets", sort: "relevance", limit: 25, page: 1 });
  });
  it("includes set filters as numbers", () => {
    const b = buildSearchBody({ ...EMPTY_SEARCH, q: "x", year_from: "2020", year_to: "2024", min_citations: "10", open_access: true, sort: "newest" }, 3, 10);
    expect(b).toMatchObject({ year_from: 2020, year_to: 2024, min_citations: 10, open_access: true, sort: "newest", page: 3, limit: 10 });
  });
  it("sends only digit field ids", () => {
    const b = buildSearchBody({ ...EMPTY_SEARCH, q: "x", field_ids: ["17", "physics", "17", "22"] });
    expect(b.field_ids).toEqual(["17", "22"]);
    expect(buildSearchBody({ ...EMPTY_SEARCH, q: "x", field_ids: ["physics"] })).not.toHaveProperty("field_ids");
  });
  it("validates the search form", () => {
    expect(searchFormError(EMPTY_SEARCH)).toMatch(/search for/);
    expect(searchFormError({ ...EMPTY_SEARCH, q: "x", year_from: "2025", year_to: "2020" })).toMatch(/after/);
    expect(searchFormError({ ...EMPTY_SEARCH, q: "x", year_from: "1200" })).toMatch(/between/);
    expect(searchFormError({ ...EMPTY_SEARCH, q: "x" })).toBeNull();
  });
  it("splits seed DOIs and limits them to five", () => {
    expect(buildSimilarBody("10.1/a\n10.1/b, 10.1/a").dois).toEqual(["10.1/a", "10.1/b"]);
    expect(similarFormError("")).toMatch(/at least/);
    expect(similarFormError("1 2 3 4 5 6")).toMatch(/at most 5/);
    expect(similarFormError("10.1/a")).toBeNull();
  });
  it("builds a save body from an OpenAlex id, else the DOI", () => {
    expect(buildSaveBody({ doi: "10.1/a", openalex_id: "W1" }, "ml, nlp ")).toEqual({ tags: ["ml", "nlp"], openalex_id: "W1" });
    expect(buildSaveBody({ doi: "10.1/a", openalex_id: null }, "", " note ")).toEqual({ tags: [], notes: "note", doi: "10.1/a" });
    expect(buildSaveBody({ doi: null, openalex_id: null })).toBeNull();
  });
  it("builds the export path", () => {
    expect(citationExportPath("ris", 4)).toBe("/citations/export?format=ris&collection_id=4");
  });
});

describe("status and error mapping", () => {
  it("maps reference statuses", () => {
    expect(refStatus("verified").tone).toBe("good");
    expect(refStatus("mismatch").tone).toBe("warn");
    expect(refStatus("not_found").tone).toBe("bad");
    expect(refStatus("unchecked").tone).toBe("plain");
    expect(refStatus("weird").text).toBe("weird");
  });
  it("explains upstream and restore errors", () => {
    expect(researchErrorMessage(new ApiError(502, "x"))).toMatch(/could not be reached/);
    expect(restoreErrorMessage(new ApiError(422, "x"))).toMatch(/Nothing was changed/);
    expect(restoreErrorMessage(new ApiError(413, "x"))).toMatch(/too large/);
    expect(restoreErrorMessage(new ApiError(503, "x"))).toMatch(/already running/);
    expect(restoreErrorMessage(new Error("boom"))).toBe("boom");
  });
});
