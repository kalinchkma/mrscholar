import { describe, expect, it } from "vitest";

import { dueItems, plainTitle } from "./deadlineAlerts";

const NOW = new Date(2027, 0, 10, 9, 0); // 2027-01-10 local
const opp = (id: number, date: string | null, title = `Opp ${id}`) => ({
  id,
  title,
  deadlines: [{ id, date, is_rolling: false, note: null, round: null }],
});

describe("dueItems window", () => {
  it("includes 0 and 7 days, excludes 8 days and past dates", () => {
    const items = dueItems(
      [opp(1, "2027-01-10"), opp(2, "2027-01-17"), opp(3, "2027-01-18"), opp(4, "2027-01-09"), opp(5, null)],
      NOW,
    );
    expect(items.map((i) => [i.id, i.days])).toEqual([[1, 0], [2, 7]]);
  });
});

describe("plainTitle", () => {
  it("trims to 80 characters and strips control characters", () => {
    expect(Array.from(plainTitle("A".repeat(200))).length).toBe(80);
    expect(plainTitle("a\n\tb\u0000c")).toBe("a b c");
  });
});
