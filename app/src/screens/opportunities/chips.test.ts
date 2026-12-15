import { describe, expect, it } from "vitest";
import { EMPTY_FILTERS } from "../../lib/filters";
import { activeChips, type ChipLookups } from "./chips";

const lookups: ChipLookups = {
  types: [], fields: [{ value: "f:1", label: "Physics" }], countries: [{ value: "DE", label: "Germany" }], fundingTypes: [],
  degreeLevels: [], tiers: [], statuses: [], sources: [], universities: [{ value: "5", label: "TU Berlin" }],
};

describe("activeChips", () => {
  it("is empty for empty filters", () => {
    expect(activeChips(EMPTY_FILTERS, lookups)).toEqual([]);
  });
  it("makes a chip per value and removes only that value", () => {
    const f = { ...EMPTY_FILTERS, q: "ai", fields: ["f:1"], countries: ["DE", "FR"], university_id: "5", free_to_apply: true, funding_types: ["full"] };
    const chips = activeChips(f, lookups);
    expect(chips.map((c) => c.text)).toEqual([
      "Search: ai", "Field: Physics", "Country: Germany", "Country: FR", "Funding: Full", "University: TU Berlin", "Free to apply",
    ]);
    const de = chips.find((c) => c.text === "Country: Germany")!;
    expect(de.remove(f).countries).toEqual(["FR"]);
    expect(chips.find((c) => c.text === "Free to apply")!.remove(f).free_to_apply).toBe(false);
  });
});
