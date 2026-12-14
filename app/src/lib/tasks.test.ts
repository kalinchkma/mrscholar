import { describe, expect, it } from "vitest";
import { findActive, findLastFinished, formatElapsed, jobPercent, pollDelay, progressLine, recentJobs, type Job } from "./tasks";

const job = (o: Partial<Job>): Job => ({
  id: "1", kind: "collect", label: "Collecting sources", status: "running", started_at: "2026-12-14T10:00:00Z", finished_at: null,
  progress: { done: null, total: null, message: null }, result: null, error: null, target: null, ...o,
});

describe("tasks helpers", () => {
  it("polls fast only while something is active", () => {
    expect(pollDelay([])).toBe(15000);
    expect(pollDelay([job({ status: "done" })])).toBe(15000);
    expect(pollDelay([job({ status: "queued" })])).toBe(2000);
  });
  it("hides finished Scheduled jobs and caps the recent list", () => {
    const many = Array.from({ length: 14 }, (_, i) => job({ id: String(i), status: "done", finished_at: `2026-12-14T11:${String(i).padStart(2, "0")}:00Z` }));
    const list = recentJobs([...many, job({ id: "s", label: "Scheduled: crawl", status: "done", finished_at: "2026-12-14T12:00:00Z" })]);
    expect(list).toHaveLength(10);
    expect(list.some((j) => j.id === "s")).toBe(false);
    expect(list[0].id).toBe("13");
  });
  it("finds jobs by kind and target", () => {
    const jobs = [job({ id: "a", kind: "professor_signals", target: "5" }), job({ id: "b", kind: "professor_signals", target: "6", status: "done" })];
    expect(findActive(jobs, "professor_signals", 5)?.id).toBe("a");
    expect(findActive(jobs, "professor_signals", 6)).toBeUndefined();
    expect(findLastFinished(jobs, "professor_signals", 6)?.id).toBe("b");
    expect(findActive(jobs, "professor_signals")?.id).toBe("a");
  });
  it("formats elapsed time, progress and percent", () => {
    expect(formatElapsed("2026-12-14T10:00:00Z", "2026-12-14T10:00:42Z")).toBe("42 s");
    expect(formatElapsed("2026-12-14T10:00:00Z", "2026-12-14T10:03:05Z")).toBe("3 min 05 s");
    expect(formatElapsed("2026-12-14T10:00:00Z", "2026-12-14T11:02:00Z")).toBe("1 h 02 min");
    expect(jobPercent(job({ progress: { done: 1, total: 4, message: null } }))).toBe(25);
    expect(jobPercent(job({}))).toBeNull();
    expect(progressLine(job({ progress: { done: 3, total: 10, message: "MIT" } }))).toBe("3 of 10 - MIT");
  });
});
