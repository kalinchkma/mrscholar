import { describe, expect, it } from "vitest";
import { countryOptions, fieldOptions, fundingNeedFromTypes, topicOptions, typesFromFundingNeed, type Vocab } from "./vocab";

const v: Vocab = {
  fields: [
    { id: 1, name: "Computer science", subfields: [{ id: 10, name: "Machine learning" }, { id: 11, name: "Robotics" }] },
    { id: 2, name: "Engineering", subfields: [{ id: 20, name: "Robotics" }, { id: 21, name: "Control" }] },
  ],
  countries: [{ code: "GB", name: "United Kingdom" }, { code: "DE", name: "Germany" }],
  funding_types: ["full"],
  opportunity_types: ["phd"],
};

describe("vocab mapping", () => {
  it("maps fields to name options", () => {
    expect(fieldOptions(v)).toEqual([
      { value: "Computer science", label: "Computer science" },
      { value: "Engineering", label: "Engineering" },
    ]);
  });
  it("groups subfields under their field and drops duplicates", () => {
    expect(topicOptions(v).map((o) => [o.value, o.group])).toEqual([
      ["Machine learning", "Computer science"], ["Robotics", "Computer science"], ["Control", "Engineering"],
    ]);
  });
  it("maps countries by name with the code as value", () => {
    expect(countryOptions(v)).toEqual([{ value: "DE", label: "Germany" }, { value: "GB", label: "United Kingdom" }]);
  });
  it("converts between funding types and funding need", () => {
    expect(fundingNeedFromTypes(["full"])).toBe("full_only");
    expect(fundingNeedFromTypes(["full", "stipend"])).toBe("partial_ok");
    expect(fundingNeedFromTypes(["partial", "self_funded"])).toBe("self_funded_ok");
    expect(fundingNeedFromTypes([])).toBe("partial_ok");
    expect(typesFromFundingNeed("full_only")).toEqual(["full"]);
    expect(fundingNeedFromTypes(typesFromFundingNeed("self_funded_ok"))).toBe("self_funded_ok");
  });
});
