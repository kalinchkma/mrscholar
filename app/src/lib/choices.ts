import type { MsOption } from "./multiselect";

/** One facet row from GET /facets/opportunities or /facets/professors. */
export interface FacetItem {
  value: string;
  count: number;
  label: string | null;
}

export type OpportunityFacets = Record<
  "types" | "countries" | "fields" | "funding_types" | "degree_levels" | "sources",
  FacetItem[]
>;

export type ProfessorFacets = Record<
  "countries" | "universities" | "topics" | "accepting_statuses" | "positions",
  FacetItem[]
>;

/** GET /vocab/options: enum values as plain strings. */
export type VocabOptions = Record<
  | "opportunity_types"
  | "funding_types"
  | "degree_levels"
  | "english_tests"
  | "opportunity_statuses"
  | "verifications"
  | "tiers"
  | "accepting_statuses"
  | "application_stages"
  | "funding_needs"
  | "outreach_statuses"
  | "template_kinds"
  | "source_kinds"
  | "source_categories",
  string[]
>;

/** Row returned by GET /universities/search. */
export interface UniversityHit {
  id: number;
  name: string;
  country: string | null;
  city: string | null;
  tier: string | null;
}

/** "full_only" -> "Full only". */
export function humanize(value: string): string {
  const s = value.replace(/_/g, " ").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

/** Enum strings -> MultiSelect options. */
export function enumOptions(values: readonly string[] | undefined, group?: string): MsOption[] {
  return (values ?? []).map((v) => ({ value: v, label: humanize(v), ...(group ? { group } : {}) }));
}

/** Facet rows -> MultiSelect options, labelled "Name (count)". */
export function facetOptions(items: readonly FacetItem[] | undefined, group?: string): MsOption[] {
  return (items ?? []).map((f) => ({
    value: f.value,
    label: `${f.label ?? f.value} (${f.count})`,
    ...(group ? { group } : {}),
  }));
}

/** Merge option lists, first occurrence of a value wins. */
export function mergeOptions(...lists: MsOption[][]): MsOption[] {
  const seen = new Set<string>();
  const out: MsOption[] = [];
  for (const list of lists) {
    for (const o of list) {
      if (!seen.has(o.value)) {
        seen.add(o.value);
        out.push(o);
      }
    }
  }
  return out;
}

/**
 * Build a query string with repeatable list params (`types=a&types=b`).
 * Empty strings, empty arrays, null and undefined are left out.
 */
export function buildQuery(params: Record<string, string | number | boolean | readonly (string | number)[] | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [key, v] of Object.entries(params)) {
    if (v === null || v === undefined || v === "") continue;
    if (Array.isArray(v)) {
      for (const item of v) {
        if (item !== "") q.append(key, String(item));
      }
    } else {
      q.append(key, String(v));
    }
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}
