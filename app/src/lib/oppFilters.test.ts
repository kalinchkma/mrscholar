import { describe, expect, it } from "vitest";
import { EMPTY_FILTERS, filtersFromInterest, filtersToQuery, resolveFilters, validCountryCodes } from "./filters";
import { countryPickOptions, fieldPickOptions } from "./oppFilters";
import type { Vocab } from "./vocab";

const vocab: Vocab = {
  fields: [
    { id: 1, name: "Computer science", subfields: [{ id: 10, name: "Robotics" }] },
    { id: 2, name: "Physics", subfields: [] },
  ],
  countries: [{ code: "DE", name: "Germany" }, { code: "JP", name: "Japan" }],
  funding_types: [],
  opportunity_types: [],
};
const params = (q: string) => new URLSearchParams(q);

describe("filtersToQuery lists", () => {
  it("sends repeatable params and nothing for empty selections", () => {
    const q = params(filtersToQuery({ ...EMPTY_FILTERS, types: ["phd", "masters"], tiers: ["top"], statuses: [], source_ids: ["3", "4"], degree_levels: ["MSc"] }));
    expect(q.getAll("types")).toEqual(["phd", "masters"]);
    expect(q.getAll("tiers")).toEqual(["top"]);
    expect(q.getAll("source_ids")).toEqual(["3", "4"]);
    expect(q.getAll("degree_levels")).toEqual(["MSc"]);
    expect(q.has("statuses")).toBe(false);
    expect(q.has("funding_types")).toBe(false);
  });
  it("maps field picks to field_ids and subfield_ids and drops free text", () => {
    const q = params(filtersToQuery({ ...EMPTY_FILTERS, fields: ["f:1", "s:10", "s:11", "Robotics"] }));
    expect(q.getAll("field_ids")).toEqual(["1"]);
    expect(q.getAll("subfield_ids")).toEqual(["10", "11"]);
    expect(q.toString()).not.toContain("Robotics");
  });
  it("sends only ISO-2 country codes", () => {
    const q = params(filtersToQuery({ ...EMPTY_FILTERS, countries: ["de", "Germany", "JP", "USA", " "] }));
    expect(q.getAll("countries")).toEqual(["DE", "JP"]);
    expect(validCountryCodes(["Germany"])).toEqual([]);
  });
  it("caps lists at 50 and encodes values", () => {
    const many = Array.from({ length: 60 }, (_, i) => `x${i}`);
    expect(params(filtersToQuery({ ...EMPTY_FILTERS, types: many })).getAll("types")).toHaveLength(50);
    expect(filtersToQuery({ ...EMPTY_FILTERS, degree_levels: ["a&b=c"] })).toContain("degree_levels=a%26b%3Dc");
  });
  it("lets chosen statuses override the default status extra", () => {
    expect(params(filtersToQuery({ ...EMPTY_FILTERS, statuses: ["closed"] }, { status: "active" })).has("status")).toBe(false);
    expect(params(filtersToQuery(EMPTY_FILTERS, { status: "active" })).get("status")).toBe("active");
  });
});

describe("resolveFilters", () => {
  it("resolves interest names to ids and codes and drops unknown ones", () => {
    const f = resolveFilters({ ...EMPTY_FILTERS, fields: ["robotics", "Physics", "Nope"], countries: ["Germany", "Atlantis"] }, vocab);
    expect(f.fields).toEqual(["s:10", "f:2"]);
    expect(f.countries).toEqual(["DE"]);
  });
  it("returns the same object when nothing needs resolving", () => {
    const f = { ...EMPTY_FILTERS, fields: ["f:1"], countries: ["DE"] };
    expect(resolveFilters(f, vocab)).toBe(f);
  });
});

describe("option builders", () => {
  it("groups subfields under their field", () => {
    expect(fieldPickOptions(vocab).map((o) => [o.value, o.group])).toEqual([["f:1", "Computer science"], ["s:10", "Computer science"], ["f:2", "Physics"]]);
    expect(fieldPickOptions(null)).toEqual([]);
  });
  it("adds facet counts to countries by code or name", () => {
    const o = countryPickOptions(vocab, [{ value: "Japan", count: 4, label: null }, { value: "ZZ", count: 1, label: null }, { value: "Mars", count: 2, label: null }]);
    expect(o.map((x) => x.label)).toEqual(["Japan (4)", "Germany", "ZZ (1)"]);
    expect(o[0].value).toBe("JP");
  });
});

describe("profile defaults never hide the whole list", () => {
  const profile = {
    opportunity_types: ["masters", "phd", "scholarship"],
    fields: ["Computer Science and Engineering", "AI", "Software Engineering", "Cyber Security"],
    topics: [], tiers: [], funding_need: "full_only", funding_types: ["full"], free_only: true,
    countries: ["USA", "UK", "Canada", "Australia", "Europe"],
  } as unknown as Parameters<typeof filtersFromInterest>[0];
  const v: Vocab = { ...vocab, countries: [{ code: "CA", name: "Canada" }, { code: "AU", name: "Australia" }] };

  it("does not send field, funding or free filters, and maps country names to codes", () => {
    const f = resolveFilters(filtersFromInterest(profile), v);
    const q = params(filtersToQuery(f));
    expect(q.has("field_ids") || q.has("subfield_ids")).toBe(false);
    expect(q.has("funding_types")).toBe(false);
    expect(q.has("free_to_apply")).toBe(false);
    const c = q.getAll("countries");
    expect(c).toEqual(expect.arrayContaining(["US", "GB", "CA", "AU", "EU", "FR", "DE"]));
    expect(q.get("include_unknown_country")).toBe("true");
  });
  it("keeps explicit manual filters strict", () => {
    const q = params(filtersToQuery({ ...EMPTY_FILTERS, funding_types: ["full"], free_to_apply: true, countries: ["DE"] }));
    expect(q.getAll("funding_types")).toEqual(["full"]);
    expect(q.get("free_to_apply")).toBe("true");
    expect(q.has("include_unknown_country")).toBe(false);
  });
});
