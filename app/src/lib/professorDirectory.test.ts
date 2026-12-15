import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { directoryQuery, EMPTY_DIRECTORY_FILTERS, safeContacts, safeLinks, worldDiscoverBody, worldDiscoverError, workHref } from "./professorDirectory";

describe("directoryQuery", () => {
  it("sends filters, has_contact and sort", () => {
    const q = new URLSearchParams(directoryQuery({ ...EMPTY_DIRECTORY_FILTERS, q: " ada ", countries: ["de", "Germany"], universityIds: ["3", "x"], topics: ["ml"], accepting: ["accepting"], hasContact: true, sort: "h_index" }, 24, 48));
    expect(q.get("q")).toBe("ada");
    expect(q.getAll("countries")).toEqual(["DE"]);
    expect(q.getAll("university_ids")).toEqual(["3"]);
    expect(q.getAll("topics")).toEqual(["ml"]);
    expect(q.getAll("accepting_statuses")).toEqual(["accepting"]);
    expect(q.get("has_contact")).toBe("true");
    expect(q.get("sort")).toBe("h_index");
    expect(q.get("offset")).toBe("48");
  });
  it("omits has_contact when off", () => {
    expect(new URLSearchParams(directoryQuery(EMPTY_DIRECTORY_FILTERS)).has("has_contact")).toBe(false);
  });
});

describe("worldDiscoverBody", () => {
  it("builds exactly one target", () => {
    expect(worldDiscoverBody("university", ["7"], ["DE"])).toEqual({ university_id: 7 });
    expect(worldDiscoverBody("country", ["7"], ["de"])).toEqual({ country_code: "DE" });
    expect(worldDiscoverBody("country", [], [])).toBeNull();
    expect(worldDiscoverBody("university", [], ["DE"])).toBeNull();
  });
  it("explains errors", () => {
    expect(worldDiscoverError(new ApiError(409, "x"))).toContain("already running");
    expect(worldDiscoverError(new ApiError(404, "x"))).toContain("No universities");
  });
});

describe("safe urls", () => {
  it("drops unsafe contact routes and links", () => {
    const routes = safeContacts([
      { kind: "email", label: "a@b.org", url: "mailto:a@b.org" },
      { kind: "homepage", label: "bad", url: "javascript:alert(1)" },
    ]);
    expect(routes.map((r) => r.kind)).toEqual(["email"]);
    expect(safeLinks([{ label: "x", url: "data:text/html,1" }, { label: "y", url: "https://y.org" }]).map((l) => l.label)).toEqual(["y"]);
  });
  it("builds work hrefs", () => {
    expect(workHref({ title: "t", year: 1, venue: null, doi: "10.1/abc", url: null })).toBe("https://doi.org/10.1/abc");
    expect(workHref({ title: "t", year: 1, venue: null, doi: "javascript:1", url: "javascript:1" })).toBeNull();
  });
});
