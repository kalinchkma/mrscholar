import { describe, expect, it } from "vitest";
import { EMPTY_FILTERS, countActiveFilters, filtersFromInterest, filtersToQuery, resolveFilters } from "./filters";
import type { InterestProfile } from "./types";

describe("filtersToQuery", () => {
  it("omits empty values and always sends sort", () => {
    expect(filtersToQuery(EMPTY_FILTERS)).toBe("sort=deadline");
  });
  it("maps every filter to its API parameter", () => {
    const q = new URLSearchParams(
      filtersToQuery(
        { ...EMPTY_FILTERS, q: " ml ", types: ["phd"], fields: ["f:2"], countries: ["DE"], funding_types: ["full"], tiers: ["top"], verification: "verified", university_id: "3", deadline_from: "2027-01-01", deadline_to: "2027-02-01", free_to_apply: true, sort: "newest" },
        { limit: 25, offset: 50 },
      ),
    );
    expect(Object.fromEntries(q)).toEqual({
      q: "ml", types: "phd", field_ids: "2", countries: "DE", funding_types: "full", tiers: "top", verification: "verified",
      university_id: "3", deadline_from: "2027-01-01", deadline_to: "2027-02-01", free_to_apply: "true", sort: "newest", limit: "25", offset: "50",
    });
  });
  it("does not send free_to_apply=false", () => {
    expect(filtersToQuery({ ...EMPTY_FILTERS, free_to_apply: false })).not.toContain("free_to_apply");
  });
  it("counts active filters without sort", () => {
    expect(countActiveFilters({ ...EMPTY_FILTERS, types: ["phd"], free_to_apply: true })).toBe(2);
  });
});

describe("filtersFromInterest", () => {
  const ip: InterestProfile = {
    id: 1, name: "x", active: true, countries: ["Germany", "Japan"], fields: ["Robotics"], topics: [],
    opportunity_types: ["phd", "masters"], tiers: [], free_only: true, funding_need: "full_only",
  };
  it("prefills filters from onboarding answers", () => {
    const f = filtersFromInterest(ip);
    expect(f).toMatchObject({ types: ["phd", "masters"], countries: ["Germany", "Japan"], include_unknown_country: true });
    // Hard filters on fields/funding/free hid every row with unknown values, so they are no longer defaults.
    expect(f).toMatchObject({ fields: [], funding_types: [], free_to_apply: false });
  });
  it("returns empty filters without a profile", () => {
    expect(filtersFromInterest(null)).toEqual(EMPTY_FILTERS);
  });
});

describe("resolveFilters", () => {
  const vocab = {
    fields: [{ id: 3, name: "Computer science", subfields: [{ id: 9, name: "Machine learning" }] }],
    countries: [{ code: "DE", name: "Germany" }],
  };
  const names = { ...EMPTY_FILTERS, fields: ["computer science", "Machine learning", "Nope"], countries: ["Germany", "Atlantis"] };

  it("maps names to ids/codes and drops unknowns", () => {
    const r = resolveFilters(names, vocab);
    expect(r.fields).toEqual(["f:3", "s:9"]);
    expect(r.countries).toEqual(["DE"]);
    const q = filtersToQuery(r);
    expect(q).toContain("countries=DE");
    expect(q).toContain("field_ids=3");
  });

  it("is idempotent and keeps already-resolved picks", () => {
    const r = resolveFilters(names, vocab);
    expect(resolveFilters(r, vocab)).toBe(r);
    const picked = { ...EMPTY_FILTERS, fields: ["f:5"], countries: ["fr"] };
    expect(resolveFilters(picked, vocab).fields).toEqual(["f:5"]);
  });
});
