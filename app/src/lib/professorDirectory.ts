import { ApiError } from "./api";
import { buildQuery } from "./choices";
import { cleanCountries } from "./peopleOptions";
import { safeOpenableUrl } from "./safeLink";
import type { Professor } from "./types";

export type ContactKind = "email" | "homepage" | "lab" | "orcid" | "openalex";
export interface ContactRoute {
  kind: ContactKind | string;
  label: string;
  url: string;
}
export interface ProfessorLink {
  label: string;
  url: string;
}
export interface RecentWork {
  title: string;
  year: number | null;
  venue: string | null;
  doi: string | null;
  url: string | null;
}

/** GET /professors item (ProfessorRead): the base professor plus the worldwide-directory fields. */
export interface ProfessorFull extends Professor {
  country_code: string | null;
  homepage_url: string | null;
  links: ProfessorLink[];
  works_count: number | null;
  recent_works: RecentWork[];
  keywords: string[];
  enriched_at: string | null;
  has_contact: boolean;
  contact: ContactRoute[];
}

export interface Coverage {
  universities: number;
  universities_with_professors: number;
  professors: number;
  with_email: number;
  with_homepage: number;
  enriched: number;
}
export interface DiscoveryStatus {
  active: Record<string, unknown> | null;
  recent_jobs: unknown[];
  last_sweep: Record<string, unknown> | null;
  coverage: Coverage;
}

export const SORT_OPTIONS = [
  { value: "name", label: "Name" },
  { value: "citations", label: "Most cited" },
  { value: "h_index", label: "h-index" },
  { value: "works", label: "Most publications" },
  { value: "recent", label: "Recently updated" },
] as const;
export type SortKey = (typeof SORT_OPTIONS)[number]["value"];

export interface DirectoryFilters {
  q: string;
  countries: string[];
  universityIds: string[];
  topics: string[];
  accepting: string[];
  hasContact: boolean;
  sort: SortKey;
}
export const EMPTY_DIRECTORY_FILTERS: DirectoryFilters = { q: "", countries: [], universityIds: [], topics: [], accepting: [], hasContact: false, sort: "name" };

export const PAGE_SIZE = 24;

const uniq = (xs: string[], keep: (x: string) => boolean = () => true): string[] => [...new Set(xs.map((x) => x.trim()).filter((x) => x !== "" && keep(x)))].slice(0, 50);

/** Query string for GET /professors. */
export function directoryQuery(f: DirectoryFilters, limit = PAGE_SIZE, offset = 0): string {
  return buildQuery({
    limit,
    offset: offset || null,
    q: f.q.trim(),
    countries: cleanCountries(f.countries),
    university_ids: uniq(f.universityIds, (x) => /^[0-9]+$/.test(x)),
    topics: uniq(f.topics),
    accepting_statuses: uniq(f.accepting),
    has_contact: f.hasContact ? "true" : null,
    sort: f.sort,
  });
}

/** True when any filter (not the sort) narrows the list. */
export function hasActiveFilters(f: DirectoryFilters): boolean {
  return !!(f.q.trim() || f.countries.length || f.universityIds.length || f.topics.length || f.accepting.length || f.hasContact);
}

/** Body for POST /professors/discovery: exactly one of university or country. */
export function worldDiscoverBody(mode: "university" | "country", universityIds: string[], countries: string[]): { university_id: number } | { country_code: string } | null {
  if (mode === "university") {
    const id = Number(universityIds[0]);
    return Number.isInteger(id) && id > 0 ? { university_id: id } : null;
  }
  const code = cleanCountries(countries)[0];
  return code ? { country_code: code } : null;
}

export function worldDiscoverError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 409) return "A professor search is already running. Wait for it to finish, then try again.";
    if (e.status === 404) return "No universities were found for that choice. Pick another country or university.";
    if (e.status === 422) return "Choose either a university or a country, then try again.";
    return `The search failed (HTTP ${e.status}).`;
  }
  return e instanceof Error ? e.message : "The search failed.";
}

export function enrichErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 422) return "This professor has no OpenAlex or ORCID profile, so there is nothing to refresh.";
    if (e.status === 404) return "This professor no longer exists.";
    return `The refresh failed (HTTP ${e.status}).`;
  }
  return e instanceof Error ? e.message : "The refresh failed.";
}

/** Country name for a two-letter code, or the code itself. */
export function countryName(code: string | null | undefined): string {
  if (!code) return "";
  try {
    return new Intl.DisplayNames(["en"], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

/** Contact routes that are safe to render as links (http, https or mailto only), original order kept. */
export function safeContacts(routes: readonly ContactRoute[] | undefined): (ContactRoute & { url: string })[] {
  return (routes ?? []).flatMap((r) => {
    const url = safeOpenableUrl(r.url);
    return url ? [{ ...r, url }] : [];
  });
}

/** Links that are safe to render (http or https only for plain links; mailto is allowed too). */
export function safeLinks(links: readonly ProfessorLink[] | undefined): ProfessorLink[] {
  return (links ?? []).flatMap((l) => {
    const url = safeOpenableUrl(l.url);
    return url ? [{ label: l.label, url }] : [];
  });
}

const GUIDANCE: Record<string, string> = {
  email: "Write a short, personal email. This is the most direct route and what most professors expect.",
  homepage: "Read the page first: look for a note on joining the group, open positions, or a contact form.",
  lab: "Check the lab page for open positions and current members before you write.",
  orcid: "The ORCID profile lists publications and sometimes a public contact. Use it to check you have the right person.",
  openalex: "The OpenAlex profile shows the person's publications. Use it to confirm identity and find co-authors to ask for an introduction.",
};
export const contactGuidance = (kind: string): string => GUIDANCE[kind] ?? "Use this link to learn more about the professor.";

/** Short title for a contact route button. */
export function contactTitle(r: Pick<ContactRoute, "kind" | "label">): string {
  if (r.label) return r.label;
  return { email: "Email", homepage: "Homepage", lab: "Lab page", orcid: "ORCID", openalex: "OpenAlex" }[r.kind] ?? "Link";
}

/** Link target for a work: its URL, else its DOI. Null when neither is safe. */
export function workHref(w: RecentWork): string | null {
  const direct = safeOpenableUrl(w.url);
  if (direct) return direct;
  if (!w.doi) return null;
  const doi = w.doi.trim();
  if (/^https?:\/\//i.test(doi)) return safeOpenableUrl(doi);
  if (/^[\w./:()<>;-]+$/.test(doi) && doi.startsWith("10.")) return `https://doi.org/${encodeURI(doi)}`;
  return null;
}
