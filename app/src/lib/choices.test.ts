import { describe, expect, it } from "vitest";
import { buildQuery, enumOptions, facetOptions, humanize, mergeOptions } from "./choices";

describe("choices", () => {
  it("humanizes enum values", () => {
    expect(humanize("full_only")).toBe("Full only");
    expect(humanize("")).toBe("");
  });

  it("maps enums and facets to options", () => {
    expect(enumOptions(["tuition_only"])).toEqual([{ value: "tuition_only", label: "Tuition only" }]);
    expect(enumOptions(undefined)).toEqual([]);
    expect(facetOptions([{ value: "DE", label: "Germany", count: 3 }], "Seen")).toEqual([
      { value: "DE", label: "Germany (3)", group: "Seen" },
    ]);
    expect(facetOptions([{ value: "AI", label: null, count: 1 }])[0].label).toBe("AI (1)");
  });

  it("merges options keeping the first value", () => {
    const a = [{ value: "x", label: "X1" }];
    const b = [{ value: "x", label: "X2" }, { value: "y", label: "Y" }];
    expect(mergeOptions(a, b)).toEqual([{ value: "x", label: "X1" }, { value: "y", label: "Y" }]);
  });

  it("builds repeatable query strings and skips empties", () => {
    expect(buildQuery({ types: ["phd", "masters"], q: "", page: 2, x: null, y: [] })).toBe(
      "?types=phd&types=masters&page=2",
    );
    expect(buildQuery({})).toBe("");
    expect(buildQuery({ q: "a&b" })).toBe("?q=a%26b");
  });
});
