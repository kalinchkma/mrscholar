import { apiFetch, apiJson, ApiError } from "./api";
import { jsonInit } from "./hooks";
import { daysUntil, nextDeadline } from "./format";
import type { Application, ApplicationStage, Opportunity, Page } from "./types";

/** Requests in flight at once during a bulk action. */
export const BULK_CONCURRENCY = 4;

/** Run `fn` over `items` with at most `limit` running at once. Never rejects: each result says ok or the error. */
export async function runLimited<T, R>(
  items: readonly T[],
  limit: number,
  fn: (item: T) => Promise<R>,
): Promise<({ ok: true; value: R } | { ok: false; error: Error })[]> {
  const out: ({ ok: true; value: R } | { ok: false; error: Error })[] = new Array(items.length);
  let next = 0;
  async function worker() {
    while (next < items.length) {
      const i = next++;
      try {
        out[i] = { ok: true, value: await fn(items[i]) };
      } catch (e) {
        out[i] = { ok: false, error: e instanceof Error ? e : new Error(String(e)) };
      }
    }
  }
  await Promise.all(Array.from({ length: Math.max(1, Math.min(limit, items.length)) }, worker));
  return out;
}

export interface BulkTrackResult {
  added: number;
  already: number;
  failed: number;
  failedIds: number[];
}

/** Every tracked opportunity id (pages of 200). */
export async function loadTrackedIds(): Promise<Set<number>> {
  const ids = new Set<number>();
  for (let offset = 0; offset < 10_000; offset += 200) {
    const page = await apiJson<Page<Application>>(`/applications?limit=200&offset=${offset}`);
    page.items.forEach((a) => ids.add(a.opportunity_id));
    if (offset + 200 >= page.total || page.items.length === 0) break;
  }
  return ids;
}

/**
 * Track many opportunities with the per-item create endpoint, a few at a time. Ids already tracked are skipped
 * (and a 409 reply counts as already tracked). Other errors are counted as failed and listed so the user can retry.
 */
export async function bulkTrack(
  ids: readonly number[],
  tracked: ReadonlySet<number>,
  concurrency = BULK_CONCURRENCY,
): Promise<BulkTrackResult> {
  const unique = [...new Set(ids)];
  const todo = unique.filter((id) => !tracked.has(id));
  const res: BulkTrackResult = { added: 0, already: unique.length - todo.length, failed: 0, failedIds: [] };
  const results = await runLimited(todo, concurrency, (id) =>
    apiJson<Application>("/applications", jsonInit("POST", { opportunity_id: id, stage: "interested" })),
  );
  results.forEach((r, i) => {
    if (r.ok) res.added += 1;
    else if (r.error instanceof ApiError && r.error.status === 409) res.already += 1;
    else {
      res.failed += 1;
      res.failedIds.push(todo[i]);
    }
  });
  return res;
}

export interface BulkChangeResult {
  ok: number;
  failed: number;
  failedIds: number[];
}

function summarize(ids: readonly number[], results: { ok: boolean }[]): BulkChangeResult {
  const failedIds = ids.filter((_, i) => !results[i].ok);
  return { ok: ids.length - failedIds.length, failed: failedIds.length, failedIds };
}

/** Move many applications to one stage. */
export async function bulkSetStage(ids: readonly number[], stage: ApplicationStage, concurrency = BULK_CONCURRENCY): Promise<BulkChangeResult> {
  const results = await runLimited(ids, concurrency, (id) => apiJson<Application>(`/applications/${id}`, jsonInit("PATCH", { stage })));
  return summarize(ids, results);
}

/** Remove many applications from the tracker. */
export async function bulkRemove(ids: readonly number[], concurrency = BULK_CONCURRENCY): Promise<BulkChangeResult> {
  const results = await runLimited(ids, concurrency, async (id) => {
    const res = await apiFetch(`/applications/${id}`, { method: "DELETE" });
    if (!res.ok) throw new ApiError(res.status, `Delete failed: HTTP ${res.status}`);
  });
  return summarize(ids, results);
}

/** One-line report for a bulk track. */
export function trackSummary(r: BulkTrackResult): string {
  const parts = [`${r.added} added`];
  if (r.already) parts.push(`${r.already} already tracked`);
  if (r.failed) parts.push(`${r.failed} failed`);
  return parts.join(", ");
}

export type Urgency = "closed" | "danger" | "warning" | "plain" | "none";

/** Deadline urgency of an opportunity: closed, under 7 days, under 30 days, later, or no dated deadline. */
export function deadlineUrgency(o: Pick<Opportunity, "deadlines">, today: Date = new Date()): { urgency: Urgency; days: number | null; date: string | null } {
  const date = nextDeadline(o.deadlines, today);
  if (!date) return { urgency: "none", days: null, date: null };
  const days = daysUntil(date, today);
  const urgency: Urgency = days < 0 ? "closed" : days < 7 ? "danger" : days < 30 ? "warning" : "plain";
  return { urgency, days, date };
}

/** Next undone step of an application (the one with the earliest due date first, else the first in order). */
export function nextStep(app: Pick<Application, "steps">): { title: string; due: string | null } | null {
  const open = app.steps.filter((s) => !s.done);
  if (open.length === 0) return null;
  const dated = open.filter((s) => s.due).sort((a, b) => (a.due ?? "").localeCompare(b.due ?? ""));
  const s = dated[0] ?? open[0];
  return { title: s.title, due: s.due };
}
