import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TasksContext, type TasksApi } from "../lib/TasksProvider";
import type { Job } from "../lib/tasks";
import { TasksIndicator, TasksList } from "./TasksIndicator";

const NOW = Date.parse("2026-12-14T10:05:00Z");
const job = (o: Partial<Job>): Job => ({
  id: "1", kind: "discovery", label: "Finding university pages", status: "running", started_at: "2026-12-14T10:00:00Z", finished_at: null,
  progress: { done: null, total: null, message: null }, result: null, error: null, target: null, ...o,
});
const api = (jobs: Job[]): TasksApi => ({
  jobs, activeJobs: jobs.filter((j) => j.status === "running"), jobFor: () => undefined, lastFinished: () => undefined,
  startJob: async () => "", refresh: async () => undefined, onJobDone: () => () => undefined,
});

describe("TasksList", () => {
  it("shows running progress and the failed job's error as plain text", () => {
    const html = renderToStaticMarkup(
      createElement(TasksList, {
        now: NOW,
        jobs: [
          job({ progress: { done: 3, total: 10, message: "MIT" } }),
          job({ id: "2", label: "Scanning <b>Ann</b>", status: "failed", error: "<script>x</script> could not be fetched", finished_at: "2026-12-14T10:01:00Z" }),
          job({ id: "3", label: "Scheduled: crawl", status: "done", finished_at: "2026-12-14T10:02:00Z" }),
        ],
      }),
    );
    expect(html).toContain("Finding university pages");
    expect(html).toContain("3 of 10 - MIT");
    expect(html).toContain("5 min 00 s");
    expect(html).toContain("could not be fetched");
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("Scheduled: crawl");
    expect(html).toContain('aria-live="polite"');
  });
  it("shows an empty message", () => {
    expect(renderToStaticMarkup(createElement(TasksList, { jobs: [], now: NOW }))).toContain("No background tasks yet");
  });
});

describe("TasksIndicator", () => {
  const render = (jobs: Job[]) => renderToStaticMarkup(createElement(TasksContext.Provider, { value: api(jobs) }, createElement(TasksIndicator)));
  it("labels the button with the running count", () => {
    const html = render([job({}), job({ id: "2" })]);
    expect(html).toContain('aria-label="Background tasks: 2 running"');
    expect(html).toContain(">2<");
  });
  it("is labelled when idle", () => {
    expect(render([])).toContain('aria-label="Background tasks: none running"');
  });
});
