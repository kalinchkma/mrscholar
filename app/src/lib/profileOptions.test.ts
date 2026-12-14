import { describe, expect, it } from "vitest";
import {
  clampQuery, englishTestOf, fundingTypesOf, nationalityOptions, previewEmpty, previewPath, universityOptions, universitySearchPath, withEnglishTest,
} from "./profileOptions";
import type { Vocab } from "./vocab";

const vocab: Vocab = {
  fields: [{ id: 1, name: "CS", subfields: [{ id: 10, name: "AI" }, { id: 11, name: "Vision" }] }, { id: 2, name: "Bio", subfields: [{ id: 10, name: "AI" }] }],
  countries: [{ code: "DE", name: "Germany" }, { code: "CA", name: "Canada" }],
  funding_types: [],
  opportunity_types: [],
};

describe("fundingTypesOf", () => {
  it("prefers funding_types and falls back to the funding need", () => {
    expect(fundingTypesOf({ funding_types: ["full", "stipend"], funding_need: "full_only" })).toEqual(["full", "stipend"]);
    expect(fundingTypesOf({ funding_need: "full_only" })).toEqual(["full"]);
    expect(fundingTypesOf(null)).toEqual(["full", "partial"]);
  });
});

describe("universities", () => {
  it("builds a capped, encoded search path", () => {
    expect(clampQuery("  " + "x".repeat(150))).toHaveLength(100);
    const p = universitySearchPath("a&b", ["DE", "Canada"], 10);
    expect(p).toBe("/universities/search?q=a%26b&country=DE&country=Canada&limit=10");
    expect(universitySearchPath("")).toBe("/universities/search?limit=50");
  });
  it("keeps selected universities first with their labels", () => {
    const known = new Map([["2", { id: 2, name: "TUM", country: "DE", city: null, tier: null }]]);
    const opts = universityOptions([{ id: 3, name: "ETH", country: null, city: null, tier: null }, { id: 2, name: "TUM", country: "DE", city: null, tier: null }], known, ["2", "9"]);
    expect(opts.map((o) => o.label)).toEqual(["TUM (DE)", "University 9", "ETH"]);
  });
});

describe("previewPath", () => {
  it("maps names to ids and skips unknown values", () => {
    expect(previewPath(vocab, ["DE", "Atlantis"], ["CS", "Custom"], ["AI"])).toBe(
      "/targets/universities/preview?countries=DE&fields=1&subfields=10&limit=12",
    );
    expect(previewPath(null, [], [], [])).toBe("/targets/universities/preview?limit=12");
    expect(previewEmpty([], [], [])).toBe(true);
  });
});

describe("english test and nationality", () => {
  const known = ["IELTS", "TOEFL"];
  it("reads and writes the test while keeping other keys", () => {
    expect(englishTestOf({ ielts: 7.5, gre: 320 }, known)).toEqual({ test: "IELTS", score: "7.5" });
    expect(englishTestOf({}, known)).toEqual({ test: "", score: "" });
    expect(withEnglishTest({ ielts: 7, gre: 320 }, known, "TOEFL", "100")).toEqual({ gre: 320, toefl: 100 });
    expect(withEnglishTest({ ielts: 7 }, known, "", "")).toEqual({});
    expect(withEnglishTest({}, known, "IELTS", "x")).toEqual({ ielts: null });
  });
  it("lists nationalities by country name", () => {
    expect(nationalityOptions(vocab).map((o) => o.value)).toEqual(["Canada", "Germany"]);
    expect(nationalityOptions(null)).toEqual([]);
  });
});
