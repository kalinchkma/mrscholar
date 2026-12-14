/** Pure helpers and types for background jobs (GET /jobs). */

export type JobKind = "collect" | "discovery" | "bootstrap" | "trends" | "professors" | "professor_signals";
export type JobStatus = "queued" | "running" | "done" | "failed";

/** Mirrors the JobOut schema. */
export interface Job {
  id: string;
  kind: string;
  label: string;
  status: JobStatus | string;
  started_at: string;
  finished_at: string | null;
  progress: { done: number | null; total: number | null; message: string | null };
  result: Record<string, unknown> | null;
  error: string | null;
  target: string | null;
}

/** Body of the 202 reply from the endpoints that start a job. */
export interface JobStarted {
  job_id: string;
  status: string;
}

export const POLL_ACTIVE_MS = 2000;
export const POLL_IDLE_MS = 15000;
export const RECENT_LIMIT = 10;

export const isActive = (j: Pick<Job, "status">): boolean => j.status === "queued" || j.status === "running";
export const isScheduled = (j: Pick<Job, "label">): boolean => j.label.startsWith("Scheduled:");

export function pollDelay(jobs: Job[]): number {
  return jobs.some(isActive) ? POLL_ACTIVE_MS : POLL_IDLE_MS;
}

/** Newest first, by start time. */
function newestFirst(a: Job, b: Job): number {
  return Date.parse(b.started_at) - Date.parse(a.started_at) || 0;
}

export function activeJobs(jobs: Job[]): Job[] {
  return jobs.filter(isActive).sort(newestFirst);
}

/** Finished jobs for the popover: newest first, Scheduled runs hidden, capped. */
export function recentJobs(jobs: Job[], limit = RECENT_LIMIT): Job[] {
  return jobs
    .filter((j) => !isActive(j) && !isScheduled(j))
    .sort((a, b) => Date.parse(b.finished_at ?? b.started_at) - Date.parse(a.finished_at ?? a.started_at) || 0)
    .slice(0, limit);
}

/** A job matches when the kind is equal and, if a target is given, the target is too. */
export function matches(j: Job, kind: string, target?: string | number | null): boolean {
  return j.kind === kind && (target == null || j.target === String(target));
}

export function findActive(jobs: Job[], kind: string, target?: string | number | null): Job | undefined {
  return activeJobs(jobs).find((j) => matches(j, kind, target));
}

export function findLastFinished(jobs: Job[], kind: string, target?: string | number | null): Job | undefined {
  return jobs
    .filter((j) => !isActive(j) && matches(j, kind, target))
    .sort((a, b) => Date.parse(b.finished_at ?? b.started_at) - Date.parse(a.finished_at ?? a.started_at) || 0)[0];
}

/** "42 s", "3 min 05 s", "1 h 02 min". */
export function formatElapsed(startIso: string, endIso: string | null, now: number = Date.now()): string {
  const start = Date.parse(startIso);
  if (Number.isNaN(start)) return "";
  const end = endIso ? Date.parse(endIso) : now;
  const sec = Math.max(0, Math.round(((Number.isNaN(end) ? now : end) - start) / 1000));
  if (sec < 60) return `${sec} s`;
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min} min ${String(sec % 60).padStart(2, "0")} s`;
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")} min`;
}

/** Whole percent 0..100 when the job reports done and total, otherwise null. */
export function jobPercent(j: Pick<Job, "progress">): number | null {
  const { done, total } = j.progress;
  if (done == null || total == null || !(total > 0)) return null;
  return Math.max(0, Math.min(100, Math.round((done / total) * 100)));
}

/** "3 of 10", the message, or both. Empty when nothing is reported. */
export function progressLine(j: Pick<Job, "progress">): string {
  const { done, total, message } = j.progress;
  const count = done != null && total != null ? `${done} of ${total}` : done != null ? `${done} done` : "";
  return [count, message ?? ""].filter(Boolean).join(" - ");
}

export const STATUS_TEXT: Record<string, string> = { queued: "Waiting", running: "Running", done: "Finished", failed: "Failed" };
export const statusText = (s: string): string => STATUS_TEXT[s] ?? "Unknown";

/** Read a numeric field out of a job result, or null. */
export function resultNumber(j: Job | undefined, key: string): number | null {
  const v = j?.result?.[key];
  return typeof v === "number" ? v : null;
}

/** Plain-language outcome for a finished job; null while it is still active. */
export function outcomeText(j: Job): string | null {
  if (isActive(j)) return null;
  if (j.status === "failed") return j.error ? `Failed: ${j.error}` : "Failed.";
  return "Finished.";
}
