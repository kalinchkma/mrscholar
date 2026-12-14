import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { apiJson } from "./api";
import { activeJobs as pickActive, findActive, findLastFinished, isActive, isScheduled, pollDelay, type Job, type JobStarted } from "./tasks";

export interface StartOptions {
  /** When a job of this kind (and target) is already active, reuse it and do not call `start`. */
  kind?: string;
  target?: string | number | null;
}

export interface TasksApi {
  jobs: Job[];
  activeJobs: Job[];
  /** Newest active job of this kind (and target, when given). */
  jobFor: (kind: string, target?: string | number | null) => Job | undefined;
  /** Newest finished job of this kind (and target, when given). */
  lastFinished: (kind: string, target?: string | number | null) => Job | undefined;
  /** Run a POST that answers 202 {job_id}; polls at once and returns the job id. Errors from `start` are thrown. */
  startJob: (start: () => Promise<JobStarted>, opts?: StartOptions) => Promise<string>;
  /** Poll now (use after starting a job some other way). */
  refresh: () => Promise<void>;
  /** Call `cb` whenever a job of this kind ends (done or failed). Returns an unsubscribe function. */
  onJobDone: (kind: string, cb: (job: Job) => void) => () => void;
}

const noop = async () => undefined;
const EMPTY: TasksApi = {
  jobs: [],
  activeJobs: [],
  jobFor: () => undefined,
  lastFinished: () => undefined,
  startJob: async () => "",
  refresh: noop,
  onJobDone: () => () => undefined,
};

export const TasksContext = createContext<TasksApi>(EMPTY);

export const useTasks = (): TasksApi => useContext(TasksContext);

/** Run `cb` when a job of `kind` ends; optionally only for one target. Always uses the latest `cb`. */
export function useJobDone(kind: string, cb: (job: Job) => void, target?: string | number | null): void {
  const { onJobDone } = useTasks();
  const ref = useRef(cb);
  useEffect(() => {
    ref.current = cb;
  });
  useEffect(
    () =>
      onJobDone(kind, (job) => {
        if (target == null || job.target === String(target)) ref.current(job);
      }),
    [onJobDone, kind, target],
  );
}

/** Current state of one kind of job: the active one (if any) and the last finished one. */
export function useJob(kind: string, target?: string | number | null): { active: Job | undefined; last: Job | undefined } {
  const { jobFor, lastFinished } = useTasks();
  return { active: jobFor(kind, target), last: lastFinished(kind, target) };
}

export interface Notice {
  id: string;
  ok: boolean;
  text: string;
}

const NOTICE_MS = 6000;

/** Mounted once in the Shell so polling and notices survive page switches. */
export function TasksProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [notices, setNotices] = useState<Notice[]>([]);
  const jobsRef = useRef<Job[]>([]);
  const seen = useRef<Map<string, string>>(new Map());
  const listeners = useRef<Map<string, Set<(j: Job) => void>>>(new Map());
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const alive = useRef(true);
  const mountedAt = useRef(0);
  const pollRef = useRef<() => Promise<void>>(async () => undefined);
  const inflight = useRef<Promise<void> | null>(null);

  const dismiss = useCallback((id: string) => setNotices((n) => n.filter((x) => x.id !== id)), []);

  const handleEnded = useCallback(
    (job: Job) => {
      listeners.current.get(job.kind)?.forEach((cb) => {
        try {
          cb(job);
        } catch {
          /* a broken subscriber must not stop the others */
        }
      });
      if (isScheduled(job)) return;
      const ok = job.status === "done";
      const notice: Notice = { id: job.id, ok, text: ok ? `${job.label}: finished.` : `${job.label}: failed${job.error ? ` - ${job.error}` : "."}` };
      setNotices((n) => [...n.filter((x) => x.id !== job.id), notice].slice(-3));
      setTimeout(() => alive.current && dismiss(job.id), NOTICE_MS);
    },
    [dismiss],
  );

  const poll = useCallback((): Promise<void> => {
    if (inflight.current) return inflight.current;
    const run = (async () => {
      let next: Job[] | null = null;
      try {
        next = await apiJson<Job[]>("/jobs");
      } catch {
        /* backend busy or starting: keep the last list and try again later */
      }
      if (!alive.current) return;
      if (next) {
        const prev = seen.current;
        for (const j of next) {
          const before = prev.get(j.id);
          const ended = !isActive(j);
          const wasActive = before !== undefined && (before === "queued" || before === "running");
          const finishedAfterMount = j.finished_at != null && Date.parse(j.finished_at) >= mountedAt.current - 1000;
          prev.set(j.id, j.status);
          if (ended && (wasActive || (before === undefined && finishedAfterMount))) handleEnded(j);
        }
        jobsRef.current = next;
        setJobs(next);
      }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => void pollRef.current(), pollDelay(jobsRef.current));
    })().finally(() => {
      inflight.current = null;
    });
    inflight.current = run;
    return run;
  }, [handleEnded]);

  useEffect(() => {
    alive.current = true;
    mountedAt.current = Date.now();
    pollRef.current = poll;
    void poll();
    return () => {
      alive.current = false;
      clearTimeout(timer.current);
    };
  }, [poll]);

  const refresh = useCallback(async () => {
    clearTimeout(timer.current);
    // A poll already in flight may predate the start; wait for it, then poll again.
    if (inflight.current) await inflight.current;
    await poll();
  }, [poll]);

  const startJob = useCallback<TasksApi["startJob"]>(
    async (start, opts) => {
      if (opts?.kind) {
        const existing = findActive(jobsRef.current, opts.kind, opts.target);
        if (existing) return existing.id;
      }
      const res = await start();
      await refresh();
      return res.job_id;
    },
    [refresh],
  );

  const onJobDone = useCallback<TasksApi["onJobDone"]>((kind, cb) => {
    const set = listeners.current.get(kind) ?? new Set();
    set.add(cb);
    listeners.current.set(kind, set);
    return () => {
      set.delete(cb);
    };
  }, []);

  const value = useMemo<TasksApi>(
    () => ({
      jobs,
      activeJobs: pickActive(jobs),
      jobFor: (kind, target) => findActive(jobs, kind, target),
      lastFinished: (kind, target) => findLastFinished(jobs, kind, target),
      startJob,
      refresh,
      onJobDone,
    }),
    [jobs, startJob, refresh, onJobDone],
  );

  return (
    <TasksContext.Provider value={value}>
      {children}
      <NoticeStack notices={notices} onDismiss={dismiss} />
    </TasksContext.Provider>
  );
}

export function NoticeStack({ notices, onDismiss }: { notices: Notice[]; onDismiss: (id: string) => void }) {
  return (
    <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-4 z-50 flex max-w-sm flex-col gap-2">
      {notices.map((n) => (
        <div key={n.id} role={n.ok ? "status" : "alert"} className="pointer-events-auto flex items-start gap-2 rounded-lg border border-line bg-surface p-3 text-sm text-fg shadow-md">
          <p className={n.ok ? "min-w-0 flex-1 break-words" : "min-w-0 flex-1 break-words text-danger"}>{n.text}</p>
          <button type="button" aria-label="Dismiss" onClick={() => onDismiss(n.id)} className="rounded px-1 text-muted hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            x
          </button>
        </div>
      ))}
    </div>
  );
}
