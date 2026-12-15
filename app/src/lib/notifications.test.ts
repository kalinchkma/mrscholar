import { beforeEach, describe, expect, it, vi } from "vitest";

const apiJson = vi.fn();
vi.mock("./api", () => ({ apiJson: (...a: unknown[]) => apiJson(...a) }));
const notifyMock = vi.fn();
let enabled = true;
vi.mock("./notify", () => ({
  notificationsEnabled: () => enabled,
  notify: (...a: unknown[]) => notifyMock(...a),
}));

import { checkDeadlines, checkNewMatches, thresholdFor } from "./notifications";

const NOW = new Date(2027, 0, 10, 9, 0);
const opp = (id: number, date: string, score = 0) => ({
  id,
  title: `Opp ${id}`,
  match: { score, reasons: [] },
  deadlines: [{ id, date, is_rolling: false, note: null, round: null }],
});
type O = ReturnType<typeof opp>;

function serve(opps: O[]) {
  apiJson.mockImplementation(async (path: string) =>
    path.startsWith("/applications")
      ? { items: opps.map((o) => ({ id: o.id, opportunity_id: o.id, stage: "preparing" })), total: opps.length }
      : { items: opps, total: opps.length },
  );
}

function setTauri(on: boolean) {
  if (on) (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
  else delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
}

beforeEach(() => {
  apiJson.mockReset();
  notifyMock.mockReset().mockResolvedValue(true);
  localStorage.clear();
  enabled = true;
  setTauri(true);
});

describe("thresholds", () => {
  it("maps days to 1, 3 or 7 and null beyond", () => {
    expect([0, 1, 2, 3, 4, 7, 8].map(thresholdFor)).toEqual([1, 1, 3, 3, 7, 7, null]);
  });
  it("notifies once per threshold as the deadline approaches", async () => {
    serve([opp(1, "2027-01-17")]); // 7 days
    expect(await checkDeadlines(NOW)).toBe(1);
    expect(await checkDeadlines(new Date(2027, 0, 11))).toBe(0); // 6 days, same threshold
    serve([opp(1, "2027-01-17")]);
    expect(await checkDeadlines(new Date(2027, 0, 14))).toBe(1); // 3 days
    expect(await checkDeadlines(new Date(2027, 0, 16))).toBe(1); // 1 day
    expect(await checkDeadlines(new Date(2027, 0, 17))).toBe(0); // today, still the 1-day threshold
    expect(notifyMock).toHaveBeenCalledTimes(3);
  });
});

describe("dedupe", () => {
  it("does not notify the same item twice", async () => {
    serve([opp(1, "2027-01-13")]);
    await checkDeadlines(NOW);
    await checkDeadlines(NOW);
    expect(notifyMock).toHaveBeenCalledTimes(1);
  });
  it("retries when sending failed", async () => {
    serve([opp(1, "2027-01-13")]);
    notifyMock.mockResolvedValueOnce(false);
    expect(await checkDeadlines(NOW)).toBe(0);
    expect(await checkDeadlines(NOW)).toBe(1);
  });
});

describe("new matches", () => {
  it("first check only records; later checks notify once about new strong matches", async () => {
    serve([opp(1, "2027-03-01", 90), opp(2, "2027-03-01", 50)]);
    expect(await checkNewMatches()).toBe(0);
    expect(notifyMock).not.toHaveBeenCalled();
    serve([opp(1, "2027-03-01", 90), opp(3, "2027-03-01", 85), opp(2, "2027-03-01", 50)]);
    expect(await checkNewMatches()).toBe(1);
    expect(notifyMock).toHaveBeenCalledWith("New strong match", "Opp 3");
    expect(await checkNewMatches()).toBe(0);
    expect(notifyMock).toHaveBeenCalledTimes(1);
  });
});

describe("disabled or outside Tauri", () => {
  it("sends and fetches nothing when the setting is off", async () => {
    enabled = false;
    serve([opp(1, "2027-01-13", 95)]);
    expect(await checkDeadlines(NOW)).toBe(0);
    expect(await checkNewMatches()).toBe(0);
    expect(apiJson).not.toHaveBeenCalled();
    expect(notifyMock).not.toHaveBeenCalled();
  });
  it("no-ops outside Tauri", async () => {
    setTauri(false);
    serve([opp(1, "2027-01-13", 95)]);
    expect(await checkDeadlines(NOW)).toBe(0);
    expect(await checkNewMatches()).toBe(0);
    expect(apiJson).not.toHaveBeenCalled();
  });
});
