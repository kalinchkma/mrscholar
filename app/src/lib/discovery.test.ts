import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("./api", async (orig) => ({ ...(await orig<typeof import("./api")>()), apiFetch: (...a: unknown[]) => apiFetch(...a) }));

import { errorDetail, fullPassHours, progressPercent, progressText, saveSetting, scheduleNote, validateBatchSize } from "./discovery";

describe("progressPercent", () => {
  it("handles ranges and empty totals", () => {
    expect(progressPercent(0, 0)).toBe(0);
    expect(progressPercent(5, 0)).toBe(0);
    expect(progressPercent(1, 3)).toBe(33);
    expect(progressPercent(3, 3)).toBe(100);
    expect(progressPercent(9, 3)).toBe(100);
    expect(progressPercent(-2, 3)).toBe(0);
  });
});

describe("fullPassHours", () => {
  it("computes from batches every 30 minutes", () => {
    expect(fullPassHours(30, 15)).toBe(1);
    expect(fullPassHours(31, 15)).toBe(1.5);
    expect(fullPassHours(1500, 15)).toBe(50);
    expect(fullPassHours(0, 15)).toBeNull();
    expect(fullPassHours(10, 0)).toBeNull();
  });
});

describe("texts", () => {
  it("builds progress and schedule text", () => {
    expect(progressText({ universities_checked: 4, universities_total: 10, pages_found: 2 })).toBe(
      "University pages: 4 of 10 universities checked · 2 scholarship pages found",
    );
    expect(scheduleNote({ universities_total: 30, batch_size: 15, scope: "all" })).toBe("Runs in the background every 30 minutes; full pass about 1 h");
    expect(scheduleNote({ universities_total: 30, batch_size: 15, scope: "off" })).toBe("Background discovery is off.");
  });
});

describe("validateBatchSize", () => {
  it("accepts 1..50 whole numbers only", () => {
    expect(validateBatchSize("1")).toBeNull();
    expect(validateBatchSize(" 50 ")).toBeNull();
    expect(validateBatchSize("")).not.toBeNull();
    expect(validateBatchSize("0")).not.toBeNull();
    expect(validateBatchSize("51")).not.toBeNull();
    expect(validateBatchSize("1.5")).not.toBeNull();
    expect(validateBatchSize("-3")).not.toBeNull();
    expect(validateBatchSize("abc")).not.toBeNull();
  });
});

describe("errorDetail and saveSetting", () => {
  beforeEach(() => apiFetch.mockReset());
  it("reads string and list details", () => {
    expect(errorDetail({ detail: "bad scope" }, "x")).toBe("bad scope");
    expect(errorDetail({ detail: [{ msg: "a" }, { msg: "b" }] }, "x")).toBe("a b");
    expect(errorDetail(null, "x")).toBe("x");
  });
  it("PUTs the value and surfaces a 422 message", async () => {
    apiFetch.mockResolvedValueOnce(new Response("{}", { status: 200 }));
    await saveSetting("discovery_batch_size", "20");
    expect(apiFetch.mock.calls[0][0]).toBe("/settings/discovery_batch_size");
    expect(JSON.parse((apiFetch.mock.calls[0][1] as RequestInit).body as string)).toEqual({ value: "20" });
    apiFetch.mockResolvedValueOnce(new Response(JSON.stringify({ detail: "must be 1..50" }), { status: 422 }));
    await expect(saveSetting("discovery_batch_size", "99")).rejects.toThrow("must be 1..50");
  });
});
