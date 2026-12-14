import { ApiError } from "./api";
import type { SourceChoice, SourceInfo, SourceStatusEntry, Trend } from "./types-research";

export const SOURCE_LABELS: Record<string, string> = {
  openalex: "OpenAlex",
  semantic_scholar: "Semantic Scholar",
  arxiv: "arXiv",
  core: "CORE",
};
export const sourceLabel = (id: string): string => SOURCE_LABELS[id] ?? id;

const ORDER = ["openalex", "semantic_scholar", "arxiv", "core"];

/** Options for the source selector. "All sources" is first and the default; unavailable sources are left out. */
export function sourceOptions(infos: SourceInfo[] | undefined): { value: SourceChoice; label: string }[] {
  const usable = infos ? ORDER.filter((id) => infos.some((i) => i.id === id && i.available)) : ORDER.slice(0, 3);
  return [{ value: "all", label: "All sources" }, ...usable.map((id) => ({ value: id as SourceChoice, label: sourceLabel(id) }))];
}
/** Names of sources the backend lists as unavailable (for example CORE without an API key). */
export const unavailableSources = (infos: SourceInfo[] | undefined): string[] =>
  (infos ?? []).filter((i) => !i.available).map((i) => sourceLabel(i.id));

/** Add the source to a search body. The default (OpenAlex) is still sent explicitly. */
export const withSource = (body: Record<string, unknown>, source: SourceChoice, author = ""): Record<string, unknown> => {
  const out: Record<string, unknown> = { ...body, source };
  const a = author.trim();
  if (a) out.author = a;
  if (!String(out.q ?? "").trim()) delete out.q;
  return out;
};

/** Messages for sources that did not answer normally. Skipped sources are explained, errors name the source. */
export function sourceNotes(status: Record<string, SourceStatusEntry> | undefined): string[] {
  if (!status) return [];
  return Object.entries(status)
    .filter(([, v]) => v.status !== "ok")
    .map(([id, v]) => `${sourceLabel(id)}: ${v.message || (v.status === "skipped" ? "skipped for these filters" : "no answer")}`);
}

export interface TrendBar {
  key: string;
  name: string;
  year: number;
  works: number;
  growth: number;
  /** Bar width, 0 to 100. */
  pct: number;
  label: string;
}
/** Growth as text, e.g. 0.256 becomes "+26%". */
export const growthLabel = (g: number): string => `${g >= 0 ? "+" : "-"}${Math.round(Math.abs(g) * 100)}%`;

/** Topics with a growth figure, fastest first, with bar widths scaled to the largest growth. */
export function trendBars(trends: Trend[], limit = 10): TrendBar[] {
  const rows = trends.filter((t) => t.growth != null).sort((a, b) => (b.growth as number) - (a.growth as number) || b.works_count - a.works_count).slice(0, limit);
  const max = Math.max(0, ...rows.map((t) => t.growth as number));
  return rows.map((t) => {
    const g = t.growth as number;
    return {
      key: `${t.field_id}-${t.topic_id}`,
      name: t.topic_name,
      year: t.year,
      works: t.works_count,
      growth: g,
      pct: max > 0 && g > 0 ? Math.max(3, Math.round((g / max) * 100)) : 0,
      label: growthLabel(g),
    };
  });
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

/** Readable error for PDF download, view and delete. */
export function pdfErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 422) return "No open-access copy of this paper is known.";
    if (e.status === 409) return "This paper already has a PDF.";
    if (e.status === 413) return "The PDF is too large to store.";
    if (e.status === 404) return "There is no PDF stored for this paper.";
    if (e.status === 502) return "An open-access copy was found but could not be downloaded (it may be too large or not a PDF).";
    if (e.status >= 500) return "The PDF could not be stored. Try again.";
  }
  return e instanceof Error ? e.message : String(e);
}

export function trendRefreshMessage(r: { status: string; found: number; added: number; error: string | null }): string {
  if (r.status === "error") return r.error ? `Refresh failed: ${r.error}` : "Refresh failed.";
  const base = `Found ${r.found} topic${r.found === 1 ? "" : "s"}, ${r.added} new.`;
  return r.status === "partial" ? `${base} Stopped early: ${r.error ?? "request budget used up"}.` : base;
}
