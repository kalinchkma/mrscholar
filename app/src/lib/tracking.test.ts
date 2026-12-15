import { beforeEach, describe, expect, it, vi } from "vitest";

const apiJson = vi.fn();
const apiFetch = vi.fn();
vi.mock("./api", async (orig) => ({
  ...(await orig<typeof import("./api")>()),
  apiJson: (...a: unknown[]) => apiJson(...a),
  apiFetch: (...a: unknown[]) => apiFetch(...a),
}));

import { ApiError } from "./api";
import { bulkRemove, bulkSetStage, bulkTrack, deadlineUrgency, nextStep, runLimited, trackSummary } from "./tracking";

beforeEach(() => {
  apiJson.mockReset();
  apiFetch.mockReset();
});

describe("runLimited", () => {
  it("never runs more than the limit at once and keeps order", async () => {
    let live = 0;
    let peak = 0;
    const r = await runLimited([1, 2, 3, 4, 5, 6, 7, 8, 9], 4, async (n) => {
      live += 1;
      peak = Math.max(peak, live);
      await new Promise((x) => setTimeout(x, 1));
      live -= 1;
      return n * 2;
    });
    expect(peak).toBe(4);
    expect(r.map((x) => (x.ok ? x.value : null))).toEqual([2, 4, 6, 8, 10, 12, 14, 16, 18]);
  });
});

describe("bulkTrack", () => {
  it("counts added, already tracked and failed", async () => {
    apiJson.mockImplementation((_p: string, init: RequestInit) => {
      const id = JSON.parse(String(init.body)).opportunity_id as number;
      if (id === 3) return Promise.reject(new ApiError(500, "boom"));
      if (id === 4) return Promise.reject(new ApiError(409, "dup"));
      return Promise.resolve({ id });
    });
    const r = await bulkTrack([1, 2, 3, 4, 5, 5], new Set([2]));
    expect(r).toEqual({ added: 2, already: 2, failed: 1, failedIds: [3] });
    expect(apiJson).toHaveBeenCalledTimes(4);
    expect(trackSummary(r)).toBe("2 added, 2 already tracked, 1 failed");
  });
});

describe("bulk stage and remove", () => {
  it("patches each id and reports failures", async () => {
    apiJson.mockImplementation((p: string) => (p === "/applications/2" ? Promise.reject(new Error("x")) : Promise.resolve({})));
    const r = await bulkSetStage([1, 2, 3], "preparing");
    expect(r).toEqual({ ok: 2, failed: 1, failedIds: [2] });
    expect(JSON.parse(String(apiJson.mock.calls[0][1].body))).toEqual({ stage: "preparing" });
  });
  it("deletes each id and treats a non-ok reply as failed", async () => {
    apiFetch.mockImplementation((p: string) => Promise.resolve({ ok: p !== "/applications/9", status: 500 }));
    const r = await bulkRemove([8, 9]);
    expect(r).toEqual({ ok: 1, failed: 1, failedIds: [9] });
  });
});

describe("helpers", () => {
  const today = new Date(2026, 5, 10);
  it("classifies deadline urgency", () => {
    const d = (date: string | null) => deadlineUrgency({ deadlines: [{ id: 1, date, is_rolling: false, note: null, round: null }] }, today).urgency;
    expect(d("2026-06-12")).toBe("danger");
    expect(d("2026-06-30")).toBe("warning");
    expect(d("2026-09-01")).toBe("plain");
    expect(d(null)).toBe("none");
    expect(deadlineUrgency({ deadlines: [{ id: 1, date: "2026-06-01", is_rolling: false, note: null, round: null }] }, today).urgency).toBe("closed");
  });
  it("picks the next open step", () => {
    expect(nextStep({ steps: [{ title: "a", done: true, due: null }] })).toBeNull();
    expect(nextStep({ steps: [{ title: "b", done: false, due: null }, { title: "c", done: false, due: "2026-07-01" }] })?.title).toBe("c");
  });
});
