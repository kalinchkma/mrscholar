import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";
import type { UniversityHit, VocabOptions } from "@/lib/choices";
import { universitySearchPath } from "@/lib/profileOptions";

/** Value that follows `value` after it has been stable for `ms`. */
export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

let cachedOptions: Promise<VocabOptions> | null = null;

/** GET /vocab/options once per session; null while loading or when it failed (pickers still accept custom values). */
export function useVocabOptions(): VocabOptions | null {
  const [vo, setVo] = useState<VocabOptions | null>(null);
  useEffect(() => {
    let live = true;
    cachedOptions ??= apiJson<VocabOptions>("/vocab/options").catch((e: unknown) => {
      cachedOptions = null;
      throw e;
    });
    cachedOptions.then((v) => live && setVo(v)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return vo;
}

/** Server-side university search for a (debounced) query. Keeps the last good hits when a request fails. */
export function useUniversitySearch(q: string, countries: readonly string[] = []): { hits: UniversityHit[]; loading: boolean; error: boolean } {
  const [state, setState] = useState<{ key: string; hits: UniversityHit[]; error: boolean } | null>(null);
  const path = universitySearchPath(q, countries);
  useEffect(() => {
    let live = true;
    apiJson<UniversityHit[]>(path)
      .then((hits) => live && setState({ key: path, hits, error: false }))
      .catch(() => live && setState((s) => ({ key: path, hits: s?.hits ?? [], error: true })));
    return () => {
      live = false;
    };
  }, [path]);
  return { hits: state?.hits ?? [], loading: state?.key !== path, error: state?.error ?? false };
}
