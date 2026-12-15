import type { Work, WorkPage } from "./research";

export type SourceId = "openalex" | "semantic_scholar" | "arxiv" | "core";
export type SourceChoice = SourceId | "all";

export interface SourceInfo {
  id: string;
  available: boolean;
}
export interface SourceList {
  items: SourceInfo[];
}
export interface SourceStatusEntry {
  status: "ok" | "skipped" | "unavailable" | "error" | string;
  message?: string;
  count: number;
  total?: number;
}

/** A paper as returned by search or the library, with the fields added by the multi-source search and PDF store. */
export type WorkExt = Work & {
  sources?: string[];
  has_pdf?: boolean;
  pdf_size?: number | null;
  pdf_source?: string | null;
};
export type WorkPageExt = Omit<WorkPage, "items"> & {
  items: WorkExt[];
  source_status?: Record<string, SourceStatusEntry>;
};

export interface AuthorHit {
  openalex_id: string;
  name: string;
  orcid: string | null;
  institution: string | null;
  institution_country: string | null;
  institutions: string[];
  works_count: number | null;
  citations: number | null;
  professor_id: number | null;
}
export interface AuthorPage {
  items: AuthorHit[];
  total: number;
  limit: number;
  offset: number;
}

export interface Trend {
  field_id: string;
  topic_id: string;
  topic_name: string;
  year: number;
  works_count: number;
  growth: number | null;
}
export interface TrendRefreshOut {
  run_id: number | null;
  status: string;
  found: number;
  added: number;
  error: string | null;
}
export interface PdfInfo {
  paper_id: number;
  sha256: string;
  size: number;
  path: string;
  source: string;
}

export interface TrendStatus {
  last_run_at: string | null;
  last_status: string | null;
  next_run_at: string | null;
  running: boolean;
}

/** One paper from GET /library/local-papers. */
export interface LocalPaper {
  id: number;
  title: string;
  year: number | null;
  venue: string | null;
  doi: string | null;
  citations: number | null;
  url: string | null;
  authors: string[];
  professors: { id: number; name: string }[];
}

/** A saved search row (/saved-searches). Paper searches carry `query.kind === "papers"`. */
export interface SavedSearchRow {
  id: number;
  name: string;
  query: Record<string, unknown>;
  notify: boolean;
}
