import type { InterestProfile, Verification } from "./types";

export interface OppFilters {
  q: string;
  types: string[];
  /** Vocab picks encoded "f:<field id>" / "s:<subfield id>". Bare names are interest defaults, resolved by resolveFilters. */
  fields: string[];
  /** ISO-2 codes. Bare names are interest defaults, resolved by resolveFilters; anything else is never sent. */
  countries: string[];
  funding_types: string[];
  degree_levels: string[];
  tiers: string[];
  statuses: string[];
  source_ids: string[];
  verification: Verification | "";
  university_id: string;
  deadline_from: string;
  deadline_to: string;
  free_to_apply: boolean;
  sort: "deadline" | "newest";
}

export const EMPTY_FILTERS: OppFilters = {
  q: "", types: [], fields: [], countries: [], funding_types: [], degree_levels: [], tiers: [], statuses: [],
  source_ids: [], verification: "", university_id: "", deadline_from: "", deadline_to: "", free_to_apply: false, sort: "deadline",
};

const MAX_PER_PARAM = 50;
const ISO2 = /^[A-Za-z]{2}$/;

/** "f:12" -> field id 12, "s:7" -> subfield id 7; anything else is not a vocab pick. */
export function parseFieldValue(v: string): { kind: "field" | "subfield"; id: number } | null {
  const m = /^([fs]):(\d+)$/.exec(v);
  if (!m) return null;
  return { kind: m[1] === "f" ? "field" : "subfield", id: Number(m[2]) };
}

export const fieldValue = (kind: "field" | "subfield", id: number) => `${kind === "field" ? "f" : "s"}:${id}`;

/** Valid ISO-2 codes only, upper-cased and de-duplicated. Free text (country names) is dropped. */
export function validCountryCodes(values: readonly string[]): string[] {
  return [...new Set(values.map((v) => v.trim()).filter((v) => ISO2.test(v)).map((v) => v.toUpperCase()))];
}

const clean = (xs: readonly string[]) => [...new Set(xs.map((x) => x.trim()).filter(Boolean))].slice(0, MAX_PER_PARAM);

/**
 * Map filter state to a query string (no leading "?"). Empty values are omitted; list filters become repeatable
 * params (types=a&types=b). Custom field text (not a vocab pick) is not sent: the backend filters fields by id only.
 */
export function filtersToQuery(
  f: OppFilters,
  extra: Record<string, string | number | undefined> = {},
): string {
  const p = new URLSearchParams();
  const set = (k: string, v: string) => {
    const t = v.trim();
    if (t) p.set(k, t);
  };
  const list = (k: string, xs: readonly (string | number)[]) => {
    for (const x of xs) p.append(k, String(x));
  };
  set("q", f.q);
  list("types", clean(f.types));
  const picks = f.fields.map(parseFieldValue).filter((x) => x !== null);
  list("field_ids", [...new Set(picks.filter((x) => x.kind === "field").map((x) => x.id))].slice(0, MAX_PER_PARAM));
  list("subfield_ids", [...new Set(picks.filter((x) => x.kind === "subfield").map((x) => x.id))].slice(0, MAX_PER_PARAM));
  list("countries", validCountryCodes(f.countries).slice(0, MAX_PER_PARAM));
  list("funding_types", clean(f.funding_types));
  list("degree_levels", clean(f.degree_levels));
  list("tiers", clean(f.tiers));
  list("statuses", clean(f.statuses));
  list("source_ids", clean(f.source_ids));
  set("verification", f.verification);
  set("university_id", f.university_id);
  set("deadline_from", f.deadline_from);
  set("deadline_to", f.deadline_to);
  if (f.free_to_apply) p.set("free_to_apply", "true");
  p.set("sort", f.sort);
  for (const [k, v] of Object.entries(extra)) {
    if (v === undefined || v === "") continue;
    if (k === "status" && f.statuses.length > 0) continue; // the user's status picks win over a screen default
    p.set(k, String(v));
  }
  return p.toString();
}

export function countActiveFilters(f: OppFilters): number {
  const { sort: _sort, ...rest } = f;
  void _sort;
  return Object.values(rest).filter((v) => (Array.isArray(v) ? v.length > 0 : v !== "" && v !== false)).length;
}

interface VocabLike {
  fields: { id: number; name: string; subfields: { id: number; name: string }[] }[];
  countries: { code: string; name: string }[];
}

/**
 * Turn name-based defaults (from the interest profile) into ids/codes once the vocabulary is known. Names that do
 * not match are dropped. Returns the same object when nothing needed resolving.
 */
export function resolveFilters(f: OppFilters, vocab: VocabLike): OppFilters {
  const needsField = f.fields.some((v) => !parseFieldValue(v));
  const needsCountry = f.countries.some((v) => !ISO2.test(v.trim()));
  if (!needsField && !needsCountry) return f;
  const fields = f.fields.flatMap((v) => {
    if (parseFieldValue(v)) return [v];
    const n = v.trim().toLowerCase();
    const fld = vocab.fields.find((x) => x.name.toLowerCase() === n);
    if (fld) return [fieldValue("field", fld.id)];
    for (const x of vocab.fields) {
      const sub = x.subfields.find((s) => s.name.toLowerCase() === n);
      if (sub) return [fieldValue("subfield", sub.id)];
    }
    return [];
  });
  const countries = f.countries.flatMap((v) => {
    const t = v.trim();
    if (ISO2.test(t)) return [t.toUpperCase()];
    const c = vocab.countries.find((x) => x.name.toLowerCase() === t.toLowerCase());
    return c ? [c.code.toUpperCase()] : [];
  });
  return { ...f, fields: [...new Set(fields)], countries: [...new Set(countries)] };
}

const TYPES = new Set<string>(["masters", "phd", "ra", "postdoc", "internship", "exchange", "short_course", "undergrad", "scholarship"]);
const TIER_SET = new Set<string>(["top", "mid", "other"]);

/** Default filters from the user's interest profile. Field and country names are resolved to ids/codes by resolveFilters. */
export function filtersFromInterest(ip: InterestProfile | null | undefined): OppFilters {
  if (!ip) return { ...EMPTY_FILTERS };
  const types = ip.opportunity_types.filter((t) => TYPES.has(t));
  const tiers = ip.tiers.filter((t) => TIER_SET.has(t));
  return {
    ...EMPTY_FILTERS,
    types,
    fields: [...ip.fields],
    countries: [...ip.countries],
    tiers,
    funding_types: ip.funding_need === "full_only" ? ["full"] : [],
    free_to_apply: ip.free_only,
  };
}
