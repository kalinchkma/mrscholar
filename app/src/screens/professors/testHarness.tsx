import type { ReactNode } from "react";
import { vi } from "vitest";
import { TasksContext, type TasksApi } from "../../lib/TasksProvider";
import { findActive, findLastFinished, type Job } from "../../lib/tasks";

/** Test double for the shared task list: set the jobs, re-render, and fire "job done" listeners by hand. */
export function makeTasks() {
  let jobs: Job[] = [];
  const listeners = new Map<string, Set<(j: Job) => void>>();
  let rerender: () => void = () => undefined;
  const onJobDone: TasksApi["onJobDone"] = (kind, cb) => {
    const set = listeners.get(kind) ?? new Set();
    set.add(cb);
    listeners.set(kind, set);
    return () => void set.delete(cb);
  };
  const startJob = vi.fn(async (start: () => Promise<{ job_id: string; status: string }>, opts?: { kind?: string; target?: string | number | null }) => {
    const res = await start();
    jobs = [job(res.job_id, opts?.kind ?? "x", "running", opts?.target == null ? null : String(opts.target))];
    rerender();
    return res.job_id;
  });
  const api = (): TasksApi => ({
    jobs,
    activeJobs: jobs.filter((j) => j.status === "running"),
    jobFor: (k, t) => findActive(jobs, k, t),
    lastFinished: (k, t) => findLastFinished(jobs, k, t),
    startJob,
    refresh: async () => undefined,
    onJobDone,
  });
  return {
    startJob,
    bind: (fn: () => void) => (rerender = fn),
    Provider: ({ children }: { children: ReactNode }) => <TasksContext.Provider value={api()}>{children}</TasksContext.Provider>,
    /** Replace the running job by a finished one and notify listeners. */
    finish: (patch: Partial<Job>) => {
      const prev = jobs[0];
      jobs = [{ ...prev, status: "done", finished_at: new Date().toISOString(), ...patch }];
      rerender();
      listeners.get(prev.kind)?.forEach((cb) => cb(jobs[0]));
    },
    setProgress: (message: string) => {
      jobs = jobs.map((j) => ({ ...j, progress: { done: 1, total: 4, message } }));
      rerender();
    },
  };
}

export function job(id: string, kind: string, status: string, target: string | null): Job {
  return { id, kind, label: kind === "professors" ? "Finding professors" : "Enriching", status, started_at: new Date().toISOString(), finished_at: null, progress: { done: null, total: null, message: null }, result: null, error: null, target };
}
