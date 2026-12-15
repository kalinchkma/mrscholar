import type { OppFilters } from "../../lib/filters";
import { EMPTY_FILTERS } from "../../lib/filters";
import type { MsOption } from "../../lib/multiselect";
import { label as pretty } from "../../lib/format";

export interface FilterChip {
  key: string;
  text: string;
  /** Filters with this chip's value removed. */
  remove: (f: OppFilters) => OppFilters;
}

export interface ChipLookups {
  types: MsOption[];
  fields: MsOption[];
  countries: MsOption[];
  fundingTypes: MsOption[];
  degreeLevels: MsOption[];
  tiers: MsOption[];
  statuses: MsOption[];
  sources: MsOption[];
  universities: { value: string; label: string }[];
}

type ListKey = "types" | "fields" | "countries" | "funding_types" | "degree_levels" | "tiers" | "statuses" | "source_ids";

const LISTS: { key: ListKey; prefix: string; lookup: keyof ChipLookups }[] = [
  { key: "types", prefix: "Type", lookup: "types" },
  { key: "fields", prefix: "Field", lookup: "fields" },
  { key: "countries", prefix: "Country", lookup: "countries" },
  { key: "funding_types", prefix: "Funding", lookup: "fundingTypes" },
  { key: "degree_levels", prefix: "Level", lookup: "degreeLevels" },
  { key: "tiers", prefix: "Tier", lookup: "tiers" },
  { key: "statuses", prefix: "Status", lookup: "statuses" },
  { key: "source_ids", prefix: "Source", lookup: "sources" },
];

/** One removable chip per active filter value. Sort is not a filter and never shows. */
export function activeChips(f: OppFilters, lookups: ChipLookups): FilterChip[] {
  const chips: FilterChip[] = [];
  const scalar = (key: keyof OppFilters, text: string) =>
    chips.push({ key: String(key), text, remove: (x) => ({ ...x, [key]: EMPTY_FILTERS[key] }) });
  if (f.q.trim()) scalar("q", `Search: ${f.q.trim()}`);
  for (const { key, prefix, lookup } of LISTS) {
    const options = lookups[lookup] as MsOption[];
    for (const v of f[key]) {
      const text = options.find((o) => o.value === v)?.label ?? pretty(v);
      chips.push({ key: `${key}:${v}`, text: `${prefix}: ${text}`, remove: (x) => ({ ...x, [key]: x[key].filter((y) => y !== v) }) });
    }
  }
  if (f.university_id) scalar("university_id", `University: ${lookups.universities.find((u) => u.value === f.university_id)?.label ?? f.university_id}`);
  if (f.verification) scalar("verification", `Verification: ${pretty(f.verification)}`);
  if (f.deadline_from) scalar("deadline_from", `From ${f.deadline_from}`);
  if (f.deadline_to) scalar("deadline_to", `Until ${f.deadline_to}`);
  if (f.free_to_apply) scalar("free_to_apply", "Free to apply");
  return chips;
}
