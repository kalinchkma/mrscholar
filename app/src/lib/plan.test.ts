import { describe, expect, it } from "vitest";
import { buildPlan } from "./plan";

describe("buildPlan", () => {
  it("counts back from the deadline and flags past dates", () => {
    const plan = buildPlan("2027-06-30", new Date(2027, 4, 1));
    expect(plan.find((p) => p.stage === "G")?.date).toBe("2027-06-23");
    expect(plan.find((p) => p.stage === "A")?.date).toBe("2027-03-02");
    expect(plan.find((p) => p.stage === "A")?.overdue).toBe(true);
    expect(plan.find((p) => p.stage === "G")?.overdue).toBe(false);
  });
  it("is empty without a deadline", () => {
    expect(buildPlan(null)).toEqual([]);
  });
});
