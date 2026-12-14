import { ApiError, apiFetch, apiJson } from "./api";
import type { DiscoveryProgress } from "./discovery";

export type AutomationKind = "feeds" | "universities" | "professors" | "trends";
export const AUTOMATION_KINDS: AutomationKind[] = ["feeds", "universities", "professors", "trends"];
export type AutomationState = "never" | "running" | "ok" | "error" | "failed" | "partial" | "skipped" | "interrupted";

/** Mirrors the /automation/status response. */
export interface SourceStatus {
  name: string;
  status: AutomationState;
  error_type: string | null;
}
export interface KindStatus {
  last_started: string | null;
  last_finished: string | null;
  status: AutomationState;
  found: number | null;
  added: number | null;
  error_type: string | null;
  /** Per-source results (feeds only); absent or empty for other kinds. */
  sources?: SourceStatus[];
}
export interface AutomationStatus {
  kinds: Record<AutomationKind, KindStatus>;
  counts: { opportunities: number; sources_auto: number; professors: number; trend_topics: number };
  running: AutomationKind[];
  /** University discovery progress (background job "universities-crawl", shown as the "universities" kind). */
  discovery: DiscoveryProgress;
}
export interface BootstrapResult {
  started: string[];
  skipped: string[];
}

export const KIND_LABELS: Record<AutomationKind, { title: string; hint: string }> = {
  feeds: { title: "Opportunity feeds", hint: "Scholarships and openings from your sources" },
  universities: { title: "University pages", hint: "Finding scholarship pages on university websites" },
  professors: { title: "Professors", hint: "Researchers matching your interests" },
  trends: { title: "Research trends", hint: "Topics that are growing in your field" },
};

export const STATUS_LABELS: Record<AutomationState, string> = {
  never: "Not run yet",
  running: "Running",
  ok: "Up to date",
  error: "Error",
  failed: "Failed",
  partial: "Partly done",
  skipped: "Skipped",
  interrupted: "Interrupted",
};

export type StatusTone = "plain" | "good" | "warn" | "bad" | "gold";
export function statusTone(s: string): StatusTone {
  switch (s) {
    case "ok": return "good";
    case "running": return "gold";
    case "partial":
    case "skipped":
    case "interrupted": return "warn";
    case "error":
    case "failed": return "bad";
    default: return "plain";
  }
}

export function statusLabel(s: string): string {
  return (STATUS_LABELS as Record<string, string>)[s] ?? "Unknown";
}

const ERROR_MESSAGES: Record<string, string> = {
  budget_exhausted: "Daily OpenAlex budget used - add a free key in Settings for more",
  unreachable: "The site could not be reached. It will be tried again later.",
  timeout: "The site took too long to answer. It will be tried again later.",
  network: "No network connection. Check your internet and try again.",
  http_error: "The site answered with an error. It will be tried again later.",
  no_website: "No website is known for this university yet.",
  internal: "Something went wrong inside MrScholar. Try again later.",
  blocked: "The site does not allow automatic access, so it was skipped.",
  error: "Something went wrong. Try again later.",
};

/** Friendly sentence for a fixed error_type word; null when there is no error. Never echoes unknown input. */
export function errorMessage(errorType: string | null | undefined): string | null {
  if (!errorType) return null;
  return ERROR_MESSAGES[errorType] ?? ERROR_MESSAGES.error;
}

/** For a partly done run: which sources failed and why, e.g. "EURAXESS: The site does not allow...". */
export function failedSourcesNote(sources: SourceStatus[] | undefined): string | null {
  const bad = (sources ?? []).filter((x) => x.status === "failed" || x.status === "error");
  if (!bad.length) return null;
  return bad.map((x) => `${x.name}: ${errorMessage(x.error_type) ?? ERROR_MESSAGES.error}`).join(" ");
}

/** "just now", "5 minutes ago", "2 days ago", or "never". `now` is injectable for tests. */
export function relativeTime(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "never";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "never";
  const sec = Math.round((now.getTime() - t) / 1000);
  if (sec < 45) return "just now";
  const unit = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"} ago`;
  const min = Math.round(sec / 60);
  if (min < 60) return unit(Math.max(min, 1), "minute");
  const hr = Math.round(min / 60);
  if (hr < 24) return unit(hr, "hour");
  return unit(Math.round(hr / 24), "day");
}

/** Poll every 5 s while anything runs, otherwise every 60 s. */
export function pollInterval(s: AutomationStatus | undefined): number {
  if (!s) return 60_000;
  const busy = s.running.length > 0 || AUTOMATION_KINDS.some((k) => s.kinds[k]?.status === "running");
  return busy ? 5_000 : 60_000;
}

export const fetchStatus = (): Promise<AutomationStatus> => apiJson<AutomationStatus>("/automation/status");

/** Start the automatic collection. 202 means started; kinds already running come back under `skipped`. */
export async function runBootstrap(): Promise<BootstrapResult> {
  const res = await apiFetch("/automation/bootstrap", { method: "POST" });
  if (!res.ok) throw new ApiError(res.status, `The run could not be started (HTTP ${res.status}).`);
  const body = (await res.json().catch(() => ({}))) as Partial<BootstrapResult>;
  return { started: body.started ?? [], skipped: body.skipped ?? [] };
}
