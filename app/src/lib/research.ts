import { ApiError } from "./api";
import { splitList } from "./format";

export interface Author {
  name: string;
  openalex_id: string | null;
  professor_id: number | null;
}
export interface Work {
  id?: number | null;
  doi: string | null;
  openalex_id: string | null;
  title: string;
  abstract: string | null;
  year: number | null;
  venue: string | null;
  authors: Author[];
  citations: number | null;
  oa_url: string | null;
  work_type: string | null;
  topics: string[];
  library_paper_id?: number | null;
  score?: number;
  reasons?: string[];
}
export interface WorkPage {
  items: Work[];
  total: number;
  limit: number;
  offset: number;
}
export interface SimilarOut {
  seeds: Work[];
  items: Work[];
}
export interface CollectionInfo {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
  paper_count: number;
}
export interface LibraryEntry {
  collection_id: number;
  paper_id: number;
  notes: string | null;
  tags: string[];
  added_at: string;
  paper: Work;
}
export interface Counted {
  name: string;
  papers: number;
  professor_id?: number | null;
}
export interface Analysis {
  paper_count: number;
  top_authors: Counted[];
  top_venues: Counted[];
  top_institutions: Counted[];
  timeline: { year: number; papers: number }[];
  keywords: Counted[];
  most_cited: { paper_id: number; title: string; year: number | null; citations: number | null }[];
}
export type CitationStyle = "apa" | "ieee" | "harvard" | "vancouver";
export const CITATION_STYLES: { value: CitationStyle; label: string }[] = [
  { value: "apa", label: "APA" },
  { value: "ieee", label: "IEEE" },
  { value: "harvard", label: "Harvard" },
  { value: "vancouver", label: "Vancouver" },
];
export interface FormatOut {
  style: string;
  items: { paper_id: number; text: string }[];
}
export interface ImportOut {
  imported: number;
  skipped: number;
  warnings: string[];
  paper_ids: number[];
}
export type RefStatus = "verified" | "mismatch" | "not_found" | "unchecked";
export interface RefResult {
  index: number;
  raw: string;
  title: string | null;
  doi: string | null;
  year: number | null;
  status: RefStatus | string;
  reasons: string[];
  match: { title: string; doi: string | null; year: number | null; source: string } | null;
}
export interface RefCheckOut {
  total: number;
  counts: Record<string, number>;
  items: RefResult[];
}
export interface SimilarityOut {
  word_count: number;
  overlap_ratio: number;
  threshold: number;
  passages: { start: number; end: number; text: string; word_count: number; paper_id: number; paper_title: string; suggestion: string }[];
  papers: { paper_id: number; title: string; cosine: number; flagged: boolean; overlapping_passages: number }[];
  note: string;
}

export interface SearchForm {
  q: string;
  year_from: string;
  year_to: string;
  open_access: boolean;
  min_citations: string;
  sort: string;
  /** OpenAlex field ids (digit strings). Anything else is dropped from the body. */
  field_ids: string[];
}
export const EMPTY_SEARCH: SearchForm = { q: "", year_from: "", year_to: "", open_access: false, min_citations: "", sort: "relevance", field_ids: [] };

const intOrUndef = (v: string): number | undefined => {
  const t = v.trim();
  return /^\d+$/.test(t) ? Number(t) : undefined;
};

/** Body for POST /papers/search. Empty filters are left out. */
export function buildSearchBody(f: SearchForm, page = 1, limit = 25): Record<string, unknown> {
  const body: Record<string, unknown> = { q: f.q.trim(), sort: f.sort, limit, page };
  const from = intOrUndef(f.year_from);
  const to = intOrUndef(f.year_to);
  const min = intOrUndef(f.min_citations);
  if (from !== undefined) body.year_from = from;
  if (to !== undefined) body.year_to = to;
  if (min !== undefined) body.min_citations = min;
  if (f.open_access) body.open_access = true;
  const ids = [...new Set(f.field_ids.filter((x) => /^[0-9]{1,5}$/.test(x)))].slice(0, 50);
  if (ids.length) body.field_ids = ids;
  return body;
}

/** Problem with the search form, or null when it can be sent. */
export function searchFormError(f: SearchForm): string | null {
  if (!f.q.trim()) return "Type a topic, title or DOI to search for.";
  const from = intOrUndef(f.year_from);
  const to = intOrUndef(f.year_to);
  for (const y of [from, to]) if (y !== undefined && (y < 1500 || y > 2200)) return "Years must be between 1500 and 2200.";
  if (from !== undefined && to !== undefined && from > to) return "The first year is after the last year.";
  return null;
}

export const MAX_SEEDS = 5;

/** Body for POST /papers/similar from free text: one DOI per line, space or comma. */
export function buildSimilarBody(text: string, limit = 20): { dois: string[]; limit: number } {
  const dois = [...new Set(text.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean))];
  return { dois, limit };
}
export function similarFormError(text: string): string | null {
  const n = buildSimilarBody(text).dois.length;
  if (n === 0) return "Add at least one DOI.";
  if (n > MAX_SEEDS) return `Use at most ${MAX_SEEDS} DOIs.`;
  return null;
}

/** Body for POST /library/collections/{id}/papers when saving a work found by search. */
export function buildSaveBody(w: Pick<Work, "doi" | "openalex_id">, tags = "", notes = ""): Record<string, unknown> | null {
  const body: Record<string, unknown> = { tags: splitList(tags) };
  if (notes.trim()) body.notes = notes.trim();
  if (w.openalex_id) body.openalex_id = w.openalex_id;
  else if (w.doi) body.doi = w.doi;
  else return null;
  return body;
}

export function citationExportPath(format: "bibtex" | "ris", collectionId: number): string {
  return `/citations/export?format=${format}&collection_id=${collectionId}`;
}
export const exportFallbackName = (format: "bibtex" | "ris"): string => (format === "ris" ? "library.ris" : "library.bib");

export const REF_STATUS: Record<string, { text: string; tone: "good" | "warn" | "bad" | "plain"; hint: string }> = {
  verified: { text: "Verified", tone: "good", hint: "A matching record was found." },
  mismatch: { text: "Check details", tone: "warn", hint: "A similar record exists but something differs." },
  not_found: { text: "Not found", tone: "bad", hint: "No matching record. It may still exist; check by hand." },
  unchecked: { text: "Not checked", tone: "plain", hint: "The lookup services could not be reached." },
};
export function refStatus(status: string): { text: string; tone: "good" | "warn" | "bad" | "plain"; hint: string } {
  return REF_STATUS[status] ?? { text: status, tone: "plain", hint: "" };
}

/** Readable error for the research endpoints. */
export function researchErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 502) return "The paper service (OpenAlex or Crossref) could not be reached. Check your internet connection and try again.";
    if (e.status === 422) return "The backend did not accept that input. Check the values and try again.";
    if (e.status === 404) return "Nothing was found for that.";
    return e.message;
  }
  return e instanceof Error ? e.message : String(e);
}

export interface RestoreResult {
  status: string;
  schema_version: number;
}
export function restoreErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 413) return "That file is too large to be a MrScholar backup.";
    if (e.status === 422) return "That file is not a valid MrScholar backup. Nothing was changed.";
    if (e.status === 409 || e.status === 503) return "Another restore is already running. Wait a moment and try again.";
    if (e.status >= 500) return "Restore failed. Your data was not changed.";
  }
  return e instanceof Error ? e.message : String(e);
}
