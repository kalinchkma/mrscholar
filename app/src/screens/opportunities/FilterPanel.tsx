import { MultiSelect } from "../../components/MultiSelect";
import { Card, SelectField, TextField, CheckField } from "../../components/ui";
import type { OppFilters } from "../../lib/filters";
import { VERIFICATION_OPTIONS } from "../../lib/options";
import type { OppOptions } from "./useOppOptions";

/** The full set of filters, shown in a panel under the toolbar. Search and sort live in the toolbar. */
export function FilterPanel({
  filters,
  set,
  opts,
  universities,
}: {
  filters: OppFilters;
  set: <K extends keyof OppFilters>(k: K, v: OppFilters[K]) => void;
  opts: OppOptions;
  universities: { value: string; label: string }[];
}) {
  return (
    <Card className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" >
      <MultiSelect label="Type" options={opts.types} value={filters.types} onChange={(v) => set("types", v)} placeholder="Any type" />
      <MultiSelect label="Field" options={opts.fields} value={filters.fields} onChange={(v) => set("fields", v)} placeholder="Any field" />
      <MultiSelect label="Country" options={opts.countries} value={filters.countries} onChange={(v) => set("countries", v)} placeholder="Any country" />
      <MultiSelect label="Funding" options={opts.fundingTypes} value={filters.funding_types} onChange={(v) => set("funding_types", v)} placeholder="Any funding" />
      <MultiSelect label="Degree level" options={opts.degreeLevels} value={filters.degree_levels} onChange={(v) => set("degree_levels", v)} allowCustom placeholder="Any level" />
      <MultiSelect label="University tier" options={opts.tiers} value={filters.tiers} onChange={(v) => set("tiers", v)} placeholder="Any tier" />
      <MultiSelect label="Status" options={opts.statuses} value={filters.statuses} onChange={(v) => set("statuses", v)} placeholder="Any status" />
      <MultiSelect label="Source" options={opts.sources} value={filters.source_ids} onChange={(v) => set("source_ids", v)} placeholder="Any source" />
      <SelectField label="University" value={filters.university_id} onChange={(v) => set("university_id", v)} options={universities} />
      <SelectField label="Verification" value={filters.verification} onChange={(v) => set("verification", v as OppFilters["verification"])} options={VERIFICATION_OPTIONS} />
      <TextField label="Deadline from" type="date" value={filters.deadline_from} onChange={(v) => set("deadline_from", v)} />
      <TextField label="Deadline to" type="date" value={filters.deadline_to} onChange={(v) => set("deadline_to", v)} />
      <div className="flex flex-col justify-end sm:col-span-2 lg:col-span-4">
        <CheckField label="Free to apply" checked={filters.free_to_apply} onChange={(v) => set("free_to_apply", v)} />
      </div>
    </Card>
  );
}
