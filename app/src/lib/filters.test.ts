import { describe, expect, it } from "vitest";
import { EMPTY_FILTERS, countActiveFilters, filtersFromInterest, filtersToQuery } from "./filters";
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
    expect(f).toMatchObject({ types: ["phd", "masters"], fields: ["Robotics"], countries: ["Germany", "Japan"], funding_types: ["full"], free_to_apply: true });
  });
  it("returns empty filters without a profile", () => {
    expect(filtersFromInterest(null)).toEqual(EMPTY_FILTERS);
  });
});
