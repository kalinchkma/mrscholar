import { act, createElement, useEffect, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Job } from "./tasks";

const apiJson = vi.fn();
vi.mock("./api", async (orig) => ({ ...(await orig<typeof import("./api")>()), apiJson: (...a: unknown[]) => apiJson(...a) }));

import { TasksProvider, useJobDone, useTasks, type TasksApi } from "./TasksProvider";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const job = (o: Partial<Job>): Job => ({
  id: "j1", kind: "trends", label: "Refreshing trends", status: "running", started_at: new Date().toISOString(), finished_at: null,
  progress: { done: null, total: null, message: null }, result: null, error: null, target: null, ...o,
});

let root: Root;
let host: HTMLElement;
const holder: { api: TasksApi } = { api: undefined as unknown as TasksApi };
const done = vi.fn();

function Probe({ children }: { children?: ReactNode }) {
  const tasks = useTasks();
  useEffect(() => {
    holder.api = tasks;
  });
  useJobDone("trends", done);
  return children ?? null;
}

const jobsCalls = () => apiJson.mock.calls.filter((c) => c[0] === "/jobs").length;
const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

beforeEach(() => {
  vi.useFakeTimers();
  apiJson.mockReset();
  done.mockReset();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
});

async function mount() {
  await act(async () => { root.render(createElement(TasksProvider, null, createElement(Probe))); });
}

describe("TasksProvider", () => {
  it("polls every 15 s while idle and every 2 s while a job is active", async () => {
    apiJson.mockResolvedValue([]);
    await mount();
    expect(jobsCalls()).toBe(1);
    await tick(14000);
    expect(jobsCalls()).toBe(1);
    await tick(1500);
    expect(jobsCalls()).toBe(2);
    apiJson.mockResolvedValue([job({})]);
    await tick(15000);
    expect(holder.api.activeJobs).toHaveLength(1);
    const n = jobsCalls();
    await tick(6000);
    expect(jobsCalls()).toBe(n + 3);
  });

  it("slows down again once the job ends and fires onJobDone once", async () => {
    apiJson.mockResolvedValue([job({})]);
    await mount();
    expect(holder.api.jobFor("trends")?.id).toBe("j1");
    apiJson.mockResolvedValue([job({ status: "done", finished_at: new Date().toISOString(), result: { found: 2 } })]);
    await tick(2100);
    expect(done).toHaveBeenCalledTimes(1);
    expect(done.mock.calls[0][0]).toMatchObject({ id: "j1", status: "done" });
    expect(holder.api.activeJobs).toHaveLength(0);
    expect(holder.api.lastFinished("trends")?.id).toBe("j1");
    const n = jobsCalls();
    await tick(10000);
    expect(jobsCalls()).toBe(n);
    expect(done).toHaveBeenCalledTimes(1);
  });

  it("startJob calls the POST then polls immediately", async () => {
    apiJson.mockResolvedValue([]);
    await mount();
    const start = vi.fn().mockResolvedValue({ job_id: "j9", status: "queued" });
    apiJson.mockResolvedValue([job({ id: "j9", status: "queued" })]);
    let id = "";
    await act(async () => { id = await holder.api.startJob(start, { kind: "trends" }); });
    expect(id).toBe("j9");
    expect(start).toHaveBeenCalledTimes(1);
    expect(holder.api.jobFor("trends")?.id).toBe("j9");
  });

  it("a duplicate start reuses the existing active job without calling the endpoint", async () => {
    apiJson.mockResolvedValue([job({ id: "j1", kind: "professors", target: "3" })]);
    await mount();
    const start = vi.fn();
    let id = "";
    await act(async () => { id = await holder.api.startJob(start, { kind: "professors" }); });
    expect(id).toBe("j1");
    expect(start).not.toHaveBeenCalled();
  });

  it("does not report jobs that were already finished before the app opened", async () => {
    apiJson.mockResolvedValue([job({ status: "done", finished_at: "2020-01-01T00:00:00Z" })]);
    await mount();
    expect(done).not.toHaveBeenCalled();
  });

  it("shows a notice with the error when a job fails, but not for Scheduled jobs", async () => {
    apiJson.mockResolvedValue([job({}), job({ id: "s1", label: "Scheduled: feeds", kind: "collect" })]);
    await mount();
    apiJson.mockResolvedValue([
      job({ status: "failed", error: "network down", finished_at: new Date().toISOString() }),
      job({ id: "s1", label: "Scheduled: feeds", kind: "collect", status: "failed", error: "x", finished_at: new Date().toISOString() }),
    ]);
    await tick(2100);
    expect(host.textContent).toContain("network down");
    expect(host.textContent).not.toContain("Scheduled");
  });
});
