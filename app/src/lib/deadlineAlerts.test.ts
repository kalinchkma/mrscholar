import { beforeEach, describe, expect, it, vi } from "vitest";

const apiJson = vi.fn();
vi.mock("./api", () => ({ apiJson: (...a: unknown[]) => apiJson(...a) }));
const notifyMock = vi.fn();
let enabled = true;
vi.mock("./notify", () => ({
  notificationsEnabled: () => enabled,
  notify: (...a: unknown[]) => notifyMock(...a),
}));

import { checkDeadlineAlerts, dueItems, plainTitle } from "./deadlineAlerts";

const NOW = new Date(2027, 0, 10, 9, 0); // 2027-01-10 local
const opp = (id: number, date: string | null, title = `Opp ${id}`) => ({
  id,
  title,
  deadlines: [{ id, date, is_rolling: false, note: null, round: null }],
});

function serve(opps: ReturnType<typeof opp>[], stage = "preparing") {
  apiJson.mockImplementation(async (path: string) =>
    path.startsWith("/applications")
      ? { items: opps.map((o) => ({ id: o.id, opportunity_id: o.id, stage })), total: opps.length }
      : { items: opps, total: opps.length },
  );
}

beforeEach(() => {
  apiJson.mockReset();
  notifyMock.mockReset().mockResolvedValue(true);
  localStorage.clear();
  enabled = true;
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

describe("checkDeadlineAlerts", () => {
  it("sends one notification per item with title and days left", async () => {
    serve([opp(1, "2027-01-13", "Fulbright"), opp(2, "2027-01-10")]);
    expect(await checkDeadlineAlerts(NOW)).toBe(2);
    expect(notifyMock).toHaveBeenCalledWith("Opp 2", "Deadline today");
    expect(notifyMock).toHaveBeenCalledWith("Fulbright", "3 days left");
  });
  it("does not repeat the same item on the same day, but does the next day", async () => {
    serve([opp(1, "2027-01-13")]);
    await checkDeadlineAlerts(NOW);
    expect(await checkDeadlineAlerts(NOW)).toBe(0);
    expect(notifyMock).toHaveBeenCalledTimes(1);
    expect(await checkDeadlineAlerts(new Date(2027, 0, 11))).toBe(1);
  });
  it("does not mark an item sent when the notification failed", async () => {
    serve([opp(1, "2027-01-13")]);
    notifyMock.mockResolvedValueOnce(false);
    expect(await checkDeadlineAlerts(NOW)).toBe(0);
    expect(await checkDeadlineAlerts(NOW)).toBe(1);
  });
  it("does nothing and fetches nothing when notifications are off", async () => {
    enabled = false;
    serve([opp(1, "2027-01-13")]);
    expect(await checkDeadlineAlerts(NOW)).toBe(0);
    expect(apiJson).not.toHaveBeenCalled();
    expect(notifyMock).not.toHaveBeenCalled();
  });
  it("ignores items that are not open applications", async () => {
    serve([opp(1, "2027-01-13")], "rejected");
    expect(await checkDeadlineAlerts(NOW)).toBe(0);
  });
  it("survives corrupt dedupe storage", async () => {
    localStorage.setItem("mrscholar.deadlineAlertsSent", "{not json");
    serve([opp(1, "2027-01-13")]);
    expect(await checkDeadlineAlerts(NOW)).toBe(1);
  });
});

describe("plainTitle", () => {
  it("trims to 80 characters and strips control characters", () => {
    expect(Array.from(plainTitle("A".repeat(200))).length).toBe(80);
    expect(plainTitle("a\n\tb\u0000c")).toBe("a b c");
  });
});
