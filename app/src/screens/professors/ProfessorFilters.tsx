import { MultiSelect } from "@/components/MultiSelect";
import { facetOptions, enumOptions, mergeOptions } from "../../lib/choices";
import { cleanCountries } from "../../lib/peopleOptions";
import { ACCEPTING_LABEL } from "../../lib/professors";
import { countryOptions, topicOptions } from "../../lib/vocab";
import type { DirectoryFilters } from "../../lib/professorDirectory";
import { CheckField, Card } from "../../components/ui";
import { UniversityPicker } from "./UniversityPicker";
import type { ProfessorFacets } from "../../lib/choices";
import { useVocabData, useVocabOptions } from "./useChoices";

/** Country, university, topic, accepting status and has-contact filters. */
export function ProfessorFilters({ filters, set, facets }: { filters: DirectoryFilters; facets: ProfessorFacets | undefined; set: <K extends keyof DirectoryFilters>(k: K, v: DirectoryFilters[K]) => void }) {
  const vocab = useVocabData();
  const vocabOpts = useVocabOptions();
  return (
    <Card className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <MultiSelect label="Country" options={mergeOptions(vocab ? countryOptions(vocab) : [], facetOptions(facets?.countries))} value={filters.countries} onChange={(v) => set("countries", cleanCountries(v))} placeholder="Any country" />
      <UniversityPicker label="University" value={filters.universityIds} onChange={(v) => set("universityIds", v)} extra={facetOptions(facets?.universities)} />
      <MultiSelect label="Topic" options={mergeOptions(facetOptions(facets?.topics), vocab ? topicOptions(vocab) : [])} value={filters.topics} onChange={(v) => set("topics", v)} allowCustom placeholder="Any topic" />
      <MultiSelect label="Taking students" options={enumOptions(vocabOpts?.accepting_statuses ?? Object.keys(ACCEPTING_LABEL))} value={filters.accepting} onChange={(v) => set("accepting", v)} placeholder="Any status" />
      <div className="flex flex-col justify-end">
        <CheckField label="Has contact details" checked={filters.hasContact} onChange={(v) => set("hasContact", v)} />
      </div>
    </Card>
  );
}
