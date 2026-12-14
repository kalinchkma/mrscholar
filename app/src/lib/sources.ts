import { ApiError, apiFetch } from "./api";
import { jsonInit } from "./hooks";
import { safeHttpUrl } from "./safeLink";
import type { Page } from "./types";

export type SourceKind = "rss" | "api" | "html" | "manual";
export const SOURCE_KINDS: SourceKind[] = ["rss", "api", "html", "manual"];
export const KIND_LABEL: Record<SourceKind, string> = { rss: "RSS feed", api: "API", html: "Web page", manual: "Manual" };

export type SourceCategory = "official_body" | "university_page" | "job_board" | "funding_api" | "professor_lab" | "paper_source" | "other";
export const SOURCE_CATEGORIES: SourceCategory[] = ["official_body", "university_page", "job_board", "funding_api", "professor_lab", "paper_source", "other"];
export const CATEGORY_LABEL: Record<SourceCategory, string> = {
  official_body: "Official body",
  university_page: "University page",
  job_board: "Job board",
  funding_api: "Funding API",
  professor_lab: "Professor / lab",
  paper_source: "Paper source",
  other: "Other",
};
export type SourceOrigin = "builtin" | "auto" | "manual";
export const SOURCE_ORIGINS: SourceOrigin[] = ["builtin", "auto", "manual"];
export const ORIGIN_LABEL: Record<SourceOrigin, string> = { builtin: "Built-in", auto: "Auto-discovered", manual: "Added by you" };

/** Mirrors SourceRead in api-schema.json. */
export interface Source {
  id: number;
  url: string;
  kind: SourceKind;
  name: string | null;
  country: string | null;
  university_id: number | null;
  parser_key: string | null;
  enabled: boolean;
  check_interval_minutes: number;
  last_checked: string | null;
  last_success: string | null;
  fail_count: number;
  content_hash: string | null;
  is_default: boolean;
  created_at: string;
  category?: SourceCategory;
  origin?: SourceOrigin;
  confidence?: number | null;
}

/** "85%" for a 0..1 confidence, or null when unknown. */
export function confidenceLabel(c: number | null | undefined): string | null {
  if (c == null || !Number.isFinite(c)) return null;
  return `${Math.round(Math.min(1, Math.max(0, c)) * 100)}%`;
}

/** Mirrors SourceIn. */
export interface SourceInput {
  url: string;
  kind: SourceKind;
  name?: string | null;
  country?: string | null;
  enabled?: boolean;
  check_interval_minutes?: number;
}

/** Mirrors SourcePatch (all fields optional). */
export type SourcePatch = Partial<SourceInput>;

export interface SourceFilter {
  kind?: SourceKind;
  enabled?: boolean;
  is_default?: boolean;
  category?: SourceCategory[];
  origin?: SourceOrigin[];
  limit?: number;
  offset?: number;
}

export const LIMITS = { url: 2048, name: 300, country: 100, minInterval: 5, maxInterval: 525600 } as const;

export type SourceErrors = Partial<Record<"url" | "kind" | "name" | "country" | "check_interval_minutes", string>>;

function hasControlOrSpace(s: string): boolean {
  for (const ch of s) {
    const c = ch.charCodeAt(0);
    if (c <= 0x20 || c === 0x7f) return true;
  }
  return /\s/.test(s);
}

/** Client-side check mirroring the backend rules. Returns a message per invalid field; empty object means valid. */
export function validateSource(input: SourceInput): SourceErrors {
  const e: SourceErrors = {};
  const url = input.url.trim();
  if (!url) e.url = "Enter the page address.";
  else if (url.length > LIMITS.url) e.url = `The address is too long (at most ${LIMITS.url} characters).`;
  else if (hasControlOrSpace(url) || !safeHttpUrl(url)) e.url = "Enter a full web address starting with http:// or https://.";
  if (!SOURCE_KINDS.includes(input.kind)) e.kind = "Choose a type.";
  if (input.name != null && input.name.trim().length > LIMITS.name) e.name = `The name is too long (at most ${LIMITS.name} characters).`;
  if (input.country != null && input.country.trim().length > LIMITS.country) e.country = `The country is too long (at most ${LIMITS.country} characters).`;
  const n = input.check_interval_minutes;
  if (n !== undefined && (!Number.isInteger(n) || n < LIMITS.minInterval || n > LIMITS.maxInterval)) {
    e.check_interval_minutes = `Use a whole number from ${LIMITS.minInterval} to ${LIMITS.maxInterval} minutes.`;
  }
  return e;
}

/** Trim text, turn blanks into null (empty strings are rejected by the backend) and normalise the URL. */
export function cleanSource(input: SourceInput): SourceInput {
  const blank = (s: string | null | undefined) => (s?.trim() ? s.trim() : null);
  return { ...input, url: safeHttpUrl(input.url) ?? input.url.trim(), name: blank(input.name), country: blank(input.country) };
}

interface ValidationItem {
  loc?: unknown[];
  msg?: string;
}

/** Plain-language message for a failed sources call. `detail` is the backend's JSON "detail" field, if any. */
export function sourceErrorMessage(status: number, detail?: unknown): string {
  if (status === 409) {
    const text = typeof detail === "string" && detail ? ` (${detail})` : "";
    return `A source with this address already exists${text}. Edit that one instead.`;
  }
  if (status === 422) {
    if (Array.isArray(detail) && detail.length) {
      const parts = (detail as ValidationItem[]).map((d) => {
        const field = Array.isArray(d.loc) ? String(d.loc[d.loc.length - 1] ?? "") : "";
        return field && field !== "body" ? `${field}: ${d.msg ?? "invalid"}` : (d.msg ?? "invalid");
      });
      return `The server rejected the source: ${parts.join("; ")}.`;
    }
    if (typeof detail === "string" && detail) return `The server rejected the source: ${detail}`;
    return "The server rejected the source. Check the address and the other fields.";
  }
  if (status === 404) return "This source no longer exists. Refresh the list.";
  return `The request failed (HTTP ${status}).`;
}

/** Message for any error thrown by the functions below. */
export function describeSourceError(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  return e instanceof Error ? e.message : "Something went wrong.";
}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await apiFetch(path, init);
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = ((await res.json()) as { detail?: unknown }).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(res.status, sourceErrorMessage(res.status, detail));
  }
  return res;
}

export function sourcesPath(f: SourceFilter = {}): string {
  const p = new URLSearchParams({ limit: String(f.limit ?? 50), offset: String(f.offset ?? 0) });
  if (f.kind) p.set("kind", f.kind);
  if (f.enabled !== undefined) p.set("enabled", String(f.enabled));
  if (f.is_default !== undefined) p.set("is_default", String(f.is_default));
  for (const c of f.category ?? []) p.append("category", c);
  for (const o of f.origin ?? []) p.append("origin", o);
  return `/sources?${p.toString()}`;
}

export async function listSources(f: SourceFilter = {}): Promise<Page<Source>> {
  return (await (await call(sourcesPath(f))).json()) as Page<Source>;
}

export async function createSource(input: SourceInput): Promise<Source> {
  const errors = validateSource(input);
  if (Object.keys(errors).length) throw new ApiError(422, Object.values(errors)[0] as string);
  return (await (await call("/sources", jsonInit("POST", cleanSource(input)))).json()) as Source;
}

export async function updateSource(id: number, patch: SourcePatch): Promise<Source> {
  if (patch.url !== undefined || patch.kind !== undefined || patch.check_interval_minutes !== undefined || patch.name || patch.country) {
    const errors = validateSource({ url: patch.url ?? "https://placeholder.invalid", kind: patch.kind ?? "html", name: patch.name, country: patch.country, check_interval_minutes: patch.check_interval_minutes });
    if (Object.keys(errors).length) throw new ApiError(422, Object.values(errors)[0] as string);
  }
  const body: SourcePatch = { ...patch };
  if (patch.url !== undefined) body.url = safeHttpUrl(patch.url) ?? patch.url.trim();
  return (await (await call(`/sources/${id}`, jsonInit("PATCH", body))).json()) as Source;
}

export async function deleteSource(id: number): Promise<void> {
  await call(`/sources/${id}`, { method: "DELETE" });
}
