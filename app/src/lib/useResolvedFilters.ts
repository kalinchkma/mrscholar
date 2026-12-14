import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { resolveFilters, type OppFilters } from "./filters";
import { loadVocab, type Vocab } from "./vocab";

/**
 * Resolve name-based interest defaults (field/country names) to vocab ids / ISO codes as soon as the vocabulary
 * loads, so every screen reading `filters` sees sendable values. A failed load leaves the filters untouched.
 * Resolution is idempotent and only touches bare names, so values the user picked afterwards are never overwritten;
 * names put back later (reset, changed interest) are resolved by the same effect.
 */
export function useResolvedFilters(filters: OppFilters, setFilters: Dispatch<SetStateAction<OppFilters>>): void {
  const [vocab, setVocab] = useState<Vocab | null>(null);
  useEffect(() => {
    let gone = false;
    loadVocab().then(
      (v) => {
        if (!gone) setVocab(v);
      },
      () => undefined,
    );
    return () => {
      gone = true;
    };
  }, []);
  useEffect(() => {
    if (!vocab) return;
    const next = resolveFilters(filters, vocab);
    if (next !== filters) setFilters((cur) => resolveFilters(cur, vocab));
  }, [vocab, filters, setFilters]);
}
