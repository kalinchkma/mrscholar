import type { FundingType, InterestProfile, OpportunityType, Tier, Verification } from "./types";

export interface OppFilters {
  q: string;
  type: OpportunityType | "";
  field: string;
  country: string;
  funding_type: FundingType | "";
  tier: Tier | "";
  verification: Verification | "";
  university_id: string;
  deadline_from: string;
  deadline_to: string;
  free_to_apply: boolean;
  sort: "deadline" | "newest";
}

export const EMPTY_FILTERS: OppFilters = {
  q: "", type: "", field: "", country: "", funding_type: "", tier: "", verification: "",
  university_id: "", deadline_from: "", deadline_to: "", free_to_apply: false, sort: "deadline",
};

/** Map filter state to a query string (no leading "?"). Empty values are omitted. */
export function filtersToQuery(
  f: OppFilters,
  extra: Record<string, string | number | undefined> = {},
): string {
  const p = new URLSearchParams();
  const set = (k: string, v: string) => {
    const t = v.trim();
    if (t) p.set(k, t);
  };
  set("q", f.q);
  set("type", f.type);
  set("field", f.field);
  set("country", f.country);
  set("funding_type", f.funding_type);
  set("tier", f.tier);
  set("verification", f.verification);
  set("university_id", f.university_id);
  set("deadline_from", f.deadline_from);
  set("deadline_to", f.deadline_to);
  if (f.free_to_apply) p.set("free_to_apply", "true");
  p.set("sort", f.sort);
  for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== "") p.set(k, String(v));
  return p.toString();
}

export function countActiveFilters(f: OppFilters): number {
  const { sort: _sort, ...rest } = f;
  void _sort;
  return Object.values(rest).filter((v) => v !== "" && v !== false).length;
}

const TYPES = new Set<string>(["masters", "phd", "ra", "postdoc", "internship", "exchange", "short_course", "undergrad", "scholarship"]);
const TIER_SET = new Set<string>(["top", "mid", "other"]);

/**
 * Default filters from the user's interest profile. The API filters take one value each, so the first
 * answer is used; the rest stay in the profile.
 */
export function filtersFromInterest(ip: InterestProfile | null | undefined): OppFilters {
  if (!ip) return { ...EMPTY_FILTERS };
  const type = ip.opportunity_types.find((t) => TYPES.has(t));
  const tier = ip.tiers.find((t) => TIER_SET.has(t));
  const fundingType: FundingType | "" = ip.funding_need === "full_only" ? "full" : "";
  return {
    ...EMPTY_FILTERS,
    type: (type as OpportunityType | undefined) ?? "",
    field: ip.fields[0] ?? "",
    country: ip.countries[0] ?? "",
    tier: (tier as Tier | undefined) ?? "",
    funding_type: fundingType,
    free_to_apply: ip.free_only,
  };
}
