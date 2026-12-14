import { describe, expect, it } from "vitest";
import { cleanCountries, cleanFieldIds, discoverBody, EMPTY_PROFESSOR_FILTERS, professorPatchBody, professorQuery, universitySearchPath } from "./peopleOptions";

describe("peopleOptions", () => {
  it("builds the professors query with repeatable params", () => {
    const q = professorQuery({ ...EMPTY_PROFESSOR_FILTERS, q: " ada ", countries: ["de", "gb"], universityIds: ["3", "x"], topics: ["ML", "NLP"], accepting: ["accepting"], positions: ["Professor"] });
    expect(q).toBe("?limit=50&q=ada&countries=DE&countries=GB&university_ids=3&topics=ML&topics=NLP&accepting_statuses=accepting&positions=Professor");
  });
  it("leaves empty filters out", () => {
    expect(professorQuery(EMPTY_PROFESSOR_FILTERS)).toBe("?limit=50");
  });
  it("drops non ISO countries and non digit field ids", () => {
    expect(cleanCountries(["Germany", "us", "US"])).toEqual(["US"]);
    expect(cleanFieldIds(["17", "physics", "17", " 22 "])).toEqual(["17", "22"]);
  });
  it("caps lists", () => {
    expect(cleanFieldIds(Array.from({ length: 80 }, (_, i) => String(i)), 10)).toHaveLength(10);
  });
  it("encodes the university search", () => {
    expect(universitySearchPath("a&b")).toBe("/universities/search?q=a%26b&limit=30");
  });
  it("builds the discover body", () => {
    expect(discoverBody([], ["x"])).toBeNull();
    expect(discoverBody(["5"], ["x", "x", " "])).toEqual({ university_id: 5, topics: ["x"] });
  });
  it("builds the patch body", () => {
    expect(professorPatchBody({ email: " ", labUrl: "", position: [], accepting: ["likely"], topics: ["a"] })).toEqual({ email: null, lab_url: null, position: null, topics: ["a"], accepting_status: "likely" });
  });
});
