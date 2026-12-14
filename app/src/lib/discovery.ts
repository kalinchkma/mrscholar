import { ApiError, apiFetch } from "./api";
import { jsonInit } from "./hooks";

export type DiscoveryScope = "all" | "targets" | "off";
export const SCOPE_KEY = "discovery_scope";
export const BATCH_KEY = "discovery_batch_size";
export const BATCH_MIN = 1;
export const BATCH_MAX = 50;
export const CRAWL_MINUTES = 30;

export const SCOPE_OPTIONS: { value: DiscoveryScope; label: string }[] = [
  { value: "all", label: "All universities (default)" },
  { value: "targets", label: "Only my target universities" },
  { value: "off", label: "Off" },
];

/** Mirrors the `discovery` block of /automation/status. */
export interface DiscoveryProgress {
  scope: string;
  batch_size: number;
  universities_total: number;
  universities_checked: number;
  pages_found: number;
}

/** Whole-number percent 0..100; 0 when there is nothing to check. */
export function progressPercent(checked: number, total: number): number {
  if (!(total > 0) || !(checked > 0)) return 0;
  return Math.min(100, Math.round((checked / total) * 100));
}

/** Hours for one full pass (batches run every 30 minutes). Null when unknown. */
export function fullPassHours(total: number, batchSize: number): number | null {
  if (!(total > 0) || !(batchSize > 0)) return null;
  const batches = Math.ceil(total / batchSize);
  const hours = (batches * CRAWL_MINUTES) / 60;
  return hours < 10 ? Math.round(hours * 10) / 10 : Math.round(hours);
}

export function progressText(p: Pick<DiscoveryProgress, "universities_checked" | "universities_total" | "pages_found">): string {
  return `University pages: ${p.universities_checked} of ${p.universities_total} universities checked · ${p.pages_found} scholarship pages found`;
}

export function scheduleNote(p: Pick<DiscoveryProgress, "universities_total" | "batch_size" | "scope">): string {
  if (p.scope === "off") return "Background discovery is off.";
  const h = fullPassHours(p.universities_total, p.batch_size);
  const base = `Runs in the background every ${CRAWL_MINUTES} minutes`;
  return h == null ? `${base}.` : `${base}; full pass about ${h} h`;
}

/** Returns an error message, or null when the text is a whole number from 1 to 50. */
export function validateBatchSize(text: string): string | null {
  const t = text.trim();
  if (!t) return `Enter a number from ${BATCH_MIN} to ${BATCH_MAX}.`;
  if (!/^\d+$/.test(t)) return "Use a whole number, for example 15.";
  const n = Number(t);
  if (n < BATCH_MIN || n > BATCH_MAX) return `Choose a number from ${BATCH_MIN} to ${BATCH_MAX}.`;
  return null;
}

export function isScope(v: string): v is DiscoveryScope {
  return v === "all" || v === "targets" || v === "off";
}

/** Pull a readable message out of a FastAPI error body (string detail, or a list of items with `msg`). */
export function errorDetail(body: unknown, fallback: string): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string" && d) return d;
  if (Array.isArray(d)) {
    const msgs = d.map((x) => (x && typeof (x as { msg?: unknown }).msg === "string" ? (x as { msg: string }).msg : "")).filter(Boolean);
    if (msgs.length) return msgs.join(" ");
  }
  return fallback;
}

/** PUT /settings/{key} with a plain-string value. Throws ApiError carrying the backend's message on failure. */
export async function saveSetting(key: string, value: string): Promise<void> {
  const res = await apiFetch(`/settings/${key}`, jsonInit("PUT", { value }));
  if (res.ok) return;
  const body = await res.json().catch(() => null);
  throw new ApiError(res.status, errorDetail(body, `The setting could not be saved (HTTP ${res.status}).`));
}
