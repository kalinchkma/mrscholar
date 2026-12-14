import { facetOptions, mergeOptions, type FacetItem } from "./choices";
import { fieldValue } from "./filters";
import type { MsOption } from "./multiselect";
import type { Vocab } from "./vocab";

/** Fields and their subfields, grouped by field name. Values are "f:<id>" / "s:<id>" (see parseFieldValue). */
export function fieldPickOptions(v: Vocab | null | undefined): MsOption[] {
  if (!v) return [];
  return v.fields.flatMap((f) => [
    { value: fieldValue("field", f.id), label: f.name, group: f.name },
    ...f.subfields.map((s) => ({ value: fieldValue("subfield", s.id), label: s.name, group: f.name })),
  ]);
}

/**
 * All vocab countries (group "All", value = ISO-2 code), labelled with the facet count when one is known. Facets key
 * countries by code or by stored name, so both are matched. Facet rows with no vocab match are kept only when they
 * are valid codes, since names cannot be sent.
 */
export function countryPickOptions(v: Vocab | null | undefined, facets: readonly FacetItem[] | undefined): MsOption[] {
  const counts = new Map<string, number>();
  for (const f of facets ?? []) counts.set(f.value.trim().toLowerCase(), (counts.get(f.value.trim().toLowerCase()) ?? 0) + f.count);
  const opts = (v?.countries ?? [])
    .map((c) => {
      const n = (counts.get(c.code.toLowerCase()) ?? 0) + (counts.get(c.name.toLowerCase()) ?? 0);
      return { value: c.code.toUpperCase(), label: n > 0 ? `${c.name} (${n})` : c.name, group: "All", n };
    })
    .sort((a, b) => b.n - a.n || a.label.localeCompare(b.label))
    .map(({ n: _n, ...o }) => {
      void _n;
      return o;
    });
  const known = new Set(opts.map((o) => o.value));
  const extra = facetOptions((facets ?? []).filter((f) => /^[A-Za-z]{2}$/.test(f.value) && !known.has(f.value.toUpperCase())), "All").map((o) => ({
    ...o,
    value: o.value.toUpperCase(),
  }));
  return mergeOptions(opts, extra);
}
