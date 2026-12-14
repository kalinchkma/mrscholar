import { useEffect, useState } from "react";
import type { ProfessorFacets, VocabOptions } from "../../lib/choices";
import { useApiQuery } from "../../lib/hooks";
import { loadVocab, type Vocab } from "../../lib/vocab";

/** Known professor values with counts. A failed load gives undefined, so pickers just have fewer options. */
export const useProfessorFacets = (): ProfessorFacets | undefined => useApiQuery<ProfessorFacets>("/facets/professors?limit=200").data;

/** Enum lists from the backend (accepting statuses, outreach statuses, ...). */
export const useVocabOptions = (): Partial<VocabOptions> | undefined => useApiQuery<Partial<VocabOptions>>("/vocab/options").data;

/** The shared vocabulary (fields, topics, countries), or null while loading or when it failed. */
export function useVocabData(): Vocab | null {
  const [vocab, setVocab] = useState<Vocab | null>(null);
  useEffect(() => {
    let live = true;
    loadVocab().then((v) => live && setVocab(v)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return vocab;
}
