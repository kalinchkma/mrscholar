import { buildQuery, enumOptions, mergeOptions, type UniversityHit, type VocabOptions } from "./choices";
import type { MsOption } from "./multiselect";
import type { InterestProfile } from "./types";
import { typesFromFundingNeed, type Vocab } from "./vocab";

export const MAX_QUERY = 100;
export const SEARCH_LIMIT = 50;

/** Interest profile as the API now returns it: funding_types is the source of truth. */
export type InterestWithFunding = InterestProfile & { funding_types?: string[]; tiers: string[] };

/** Funding types of a stored profile; older profiles without the list fall back to their funding need. */
export function fundingTypesOf(ip: Pick<InterestWithFunding, "funding_types" | "funding_need"> | null | undefined): string[] {
  if (ip?.funding_types) return ip.funding_types;
  return typesFromFundingNeed(ip?.funding_need);
}

export const clampQuery = (q: string): string => q.trim().slice(0, MAX_QUERY);

/** GET /universities/search path. */
export function universitySearchPath(q: string, countries: readonly string[] = [], limit = SEARCH_LIMIT): string {
  return `/universities/search${buildQuery({ q: clampQuery(q), country: countries, limit })}`;
}

export function universityOption(u: UniversityHit): MsOption {
  return { value: String(u.id), label: u.country ? `${u.name} (${u.country})` : u.name };
}

/** Options for the picker: the selected universities (known ones keep their label) first, then search hits. */
export function universityOptions(hits: readonly UniversityHit[], known: ReadonlyMap<string, UniversityHit>, selected: readonly string[]): MsOption[] {
  const chosen = selected.map((id) => {
    const u = known.get(id);
    return u ? universityOption(u) : { value: id, label: `University ${id}` };
  });
  return mergeOptions(chosen, hits.map(universityOption));
}

/** GET /targets/universities/preview path from the picked names; unknown (custom) names are skipped. */
export function previewPath(vocab: Vocab | null, countries: readonly string[], fields: readonly string[], topics: readonly string[], limit = 12): string {
  const fieldIds: number[] = [];
  const subIds: number[] = [];
  for (const f of vocab?.fields ?? []) {
    if (fields.includes(f.name)) fieldIds.push(f.id);
    for (const s of f.subfields) if (topics.includes(s.name) && !subIds.includes(s.id)) subIds.push(s.id);
  }
  const iso = countries.filter((c) => /^[A-Za-z]{2}$/.test(c));
  return `/targets/universities/preview${buildQuery({ countries: iso.slice(0, 50), fields: fieldIds.slice(0, 50), subfields: subIds.slice(0, 50), limit })}`;
}

/** True when there is nothing to base a preview on. */
export const previewEmpty = (countries: readonly string[], fields: readonly string[], topics: readonly string[]): boolean =>
  countries.length + fields.length + topics.length === 0;

export const optionsOf = (vo: VocabOptions | null, key: keyof VocabOptions, group?: string): MsOption[] => enumOptions(vo?.[key], group);

/** Plain-string options where label equals value (degree levels, English tests). */
export const stringOptions = (xs: readonly string[] | undefined): MsOption[] => (xs ?? []).map((v) => ({ value: v, label: v }));

/** Nationalities are stored as the country name. */
export const nationalityOptions = (v: Vocab | null): MsOption[] =>
  [...(v?.countries ?? [])].sort((a, b) => a.name.localeCompare(b.name)).map((c) => ({ value: c.name, label: c.name }));

/** The English test recorded in profile.tests, keyed by lowercase test name (for example {"ielts": 7.5}). */
export function englishTestOf(tests: Record<string, unknown>, known: readonly string[]): { test: string; score: string } {
  for (const name of known) {
    const key = name.toLowerCase();
    if (key in tests) return { test: name, score: tests[key] === null || tests[key] === undefined ? "" : String(tests[key]) };
  }
  return { test: "", score: "" };
}

/** Replace the English test entry, keeping every other key. */
export function withEnglishTest(tests: Record<string, unknown>, known: readonly string[], test: string, score: string): Record<string, unknown> {
  const out: Record<string, unknown> = { ...tests };
  for (const name of known) delete out[name.toLowerCase()];
  if (test) {
    const n = score.trim() === "" ? NaN : Number(score);
    out[test.toLowerCase()] = Number.isNaN(n) ? null : n;
  }
  return out;
}
