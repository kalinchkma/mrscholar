import { useEffect, useMemo, useState } from "react";
import { enumOptions, facetOptions, mergeOptions, type OpportunityFacets, type VocabOptions } from "../../lib/choices";
import { useApiQuery } from "../../lib/hooks";
import { countryPickOptions, fieldPickOptions } from "../../lib/oppFilters";
import type { MsOption } from "../../lib/multiselect";
import { loadVocab, type Vocab } from "../../lib/vocab";

export interface OppOptions {
  types: MsOption[];
  fields: MsOption[];
  countries: MsOption[];
  fundingTypes: MsOption[];
  degreeLevels: MsOption[];
  tiers: MsOption[];
  statuses: MsOption[];
  sources: MsOption[];
  vocab: Vocab | null;
}

/** Filter options from /vocab/options, /facets/opportunities and /vocab. Any one failing just leaves its lists empty. */
export function useOppOptions(): OppOptions {
  const vocabOptions = useApiQuery<VocabOptions>("/vocab/options").data;
  const facets = useApiQuery<OpportunityFacets>("/facets/opportunities?limit=200").data;
  const [vocab, setVocab] = useState<Vocab | null>(null);
  useEffect(() => {
    let live = true;
    loadVocab().then((v) => live && setVocab(v), () => undefined);
    return () => {
      live = false;
    };
  }, []);

  return useMemo(
    () => ({
      types: mergeOptions(facetOptions(facets?.types), enumOptions(vocabOptions?.opportunity_types)),
      fields: fieldPickOptions(vocab),
      countries: countryPickOptions(vocab, facets?.countries),
      fundingTypes: mergeOptions(facetOptions(facets?.funding_types), enumOptions(vocabOptions?.funding_types)),
      degreeLevels: mergeOptions(facetOptions(facets?.degree_levels), enumOptions(vocabOptions?.degree_levels)),
      tiers: enumOptions(vocabOptions?.tiers ?? ["top", "mid", "other"]),
      statuses: enumOptions(vocabOptions?.opportunity_statuses),
      sources: facetOptions(facets?.sources),
      vocab,
    }),
    [vocabOptions, facets, vocab],
  );
}
