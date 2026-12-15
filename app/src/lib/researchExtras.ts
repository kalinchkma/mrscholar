import { ApiError } from "./api";
import { formatDateTime } from "./format";
import { buildSearchBody, EMPTY_SEARCH, type SearchForm } from "./research";
import type { SavedSearchRow, SourceChoice, SourceInfo, SourceStatusEntry, Trend, TrendStatus } from "./types-research";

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
  fieldId: string;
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
      fieldId: t.field_id,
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

/** Header line of the Trends tab: when the topics were last refreshed and when the job runs next. */
export function trendStatusText(s: TrendStatus | undefined, now: Date = new Date()): string {
  if (!s?.last_run_at) return "Never refreshed \u2014 first run is scheduled about 12 min after app start";
  const last = `Last refreshed ${formatDateTime(s.last_run_at)}`;
  if (!s.next_run_at) return last;
  const due = new Date(s.next_run_at).getTime() <= now.getTime();
  return `${last} \u00b7 ${due ? "next automatic run is due" : `next automatic run ${formatDateTime(s.next_run_at)}`}`;
}

/** What the Search tab is filled with when another tab sends the user there. */
export interface SearchPreset {
  q: string;
  field_ids: string[];
}
export const topicSearchPreset = (topic: string, fieldId: string): SearchPreset => ({
  q: topic.trim().slice(0, 300),
  field_ids: /^[0-9]{1,5}$/.test(fieldId) ? [fieldId] : [],
});

export const LOCAL_PAGE = 25;
export interface LocalPaperFilters {
  q: string;
  yearFrom: string;
  yearTo: string;
  professor: string;
  offset: number;
}
export const EMPTY_LOCAL: LocalPaperFilters = { q: "", yearFrom: "", yearTo: "", professor: "", offset: 0 };

/** Year as an integer in the range the backend accepts, or undefined. */
const validYear = (v: string): number | undefined => {
  const t = v.trim();
  const n = /^\d{4}$/.test(t) ? Number(t) : NaN;
  return n >= 1500 && n <= 2200 ? n : undefined;
};
/** Problem with the local-papers filters, or null. */
export function localFilterError(f: LocalPaperFilters): string | null {
  if (f.yearFrom.trim() && validYear(f.yearFrom) === undefined) return "Years must be four digits between 1500 and 2200.";
  if (f.yearTo.trim() && validYear(f.yearTo) === undefined) return "Years must be four digits between 1500 and 2200.";
  const a = validYear(f.yearFrom);
  const b = validYear(f.yearTo);
  if (a !== undefined && b !== undefined && a > b) return "The first year is after the last year.";
  return null;
}
/** GET path for the local papers list. Empty or invalid filters are left out. */
export function localPapersPath(f: LocalPaperFilters): string {
  const p = new URLSearchParams({ limit: String(LOCAL_PAGE), offset: String(Math.max(0, f.offset)) });
  if (f.q.trim()) p.set("q", f.q.trim().slice(0, 200));
  if (f.professor.trim()) p.set("professor", f.professor.trim().slice(0, 100));
  const a = validYear(f.yearFrom);
  const b = validYear(f.yearTo);
  if (a !== undefined) p.set("year_from", String(a));
  if (b !== undefined) p.set("year_to", String(b));
  return `/library/local-papers?${p.toString()}`;
}

/** Everything the Search tab needs to repeat a search. */
export interface SearchState {
  form: SearchForm;
  author: string;
  source: SourceChoice;
}
export const isPaperSearch = (s: SavedSearchRow): boolean => s.query?.kind === "papers";

/** Default chip label for a search: the words, else the author. */
export function savedSearchName(st: SearchState): string {
  const base = st.form.q.trim() || (st.author.trim() ? `Author: ${st.author.trim()}` : "Search");
  return base.length > 60 ? `${base.slice(0, 57)}...` : base;
}
/** Body for POST /saved-searches. The query holds the same filters as the search body, tagged as a paper search. */
export function savedSearchBody(st: SearchState, name = savedSearchName(st)): { name: string; query: Record<string, unknown>; notify: false } {
  const query: Record<string, unknown> = { ...buildSearchBody(st.form), kind: "papers", source: st.source };
  delete query.page;
  delete query.limit;
  if (!String(query.q ?? "").trim()) delete query.q;
  if (st.author.trim()) query.author = st.author.trim();
  return { name, query, notify: false };
}
const str = (v: unknown): string => (typeof v === "number" || typeof v === "string" ? String(v) : "");
/** Rebuild the search state from a saved query. Unknown or malformed values fall back to defaults. */
export function restoreSearch(row: SavedSearchRow): SearchState {
  const q = row.query ?? {};
  const source = ["openalex", "semantic_scholar", "arxiv", "core", "all"].includes(q.source as string) ? (q.source as SourceChoice) : "all";
  const ids = Array.isArray(q.field_ids) ? (q.field_ids as unknown[]).filter((x): x is string => typeof x === "string" && /^[0-9]{1,5}$/.test(x)) : [];
  return {
    form: {
      ...EMPTY_SEARCH,
      q: str(q.q),
      year_from: str(q.year_from),
      year_to: str(q.year_to),
      min_citations: str(q.min_citations),
      open_access: q.open_access === true,
      sort: ["relevance", "citations", "newest"].includes(q.sort as string) ? (q.sort as string) : "relevance",
      field_ids: ids,
    },
    author: str(q.author),
    source,
  };
}
