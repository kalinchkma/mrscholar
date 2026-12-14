import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";
import { previewEmpty, previewPath } from "@/lib/profileOptions";
import type { Vocab } from "@/lib/vocab";
import { useDebounced } from "./hooks";
import type { Targets } from "./TargetUniversities";

/** Live fetch of GET /targets/universities/preview for the picks so far. Nothing is saved. */
export function usePreview(vocab: Vocab | null, countries: string[], fields: string[], topics: string[], enabled = true) {
  const key = JSON.stringify([countries, fields, topics, vocab ? 1 : 0]);
  const debounced = useDebounced(key, 400);
  const [state, setState] = useState<{ key: string; data?: Targets; error?: Error } | null>(null);
  const [nonce, setNonce] = useState(0);
  const skip = !enabled || previewEmpty(countries, fields, topics);
  const path = previewPath(vocab, countries, fields, topics);

  useEffect(() => {
    if (skip || debounced !== key) return;
    let live = true;
    const k = `${nonce}|${key}`;
    apiJson<Targets>(path)
      .then((data) => live && setState({ key: k, data }))
      .catch((e: unknown) => live && setState({ key: k, error: e instanceof Error ? e : new Error(String(e)) }));
    return () => {
      live = false;
    };
  }, [debounced, key, nonce, path, skip]);

  const fresh = state?.key === `${nonce}|${key}` ? state : null;
  return { skip, data: skip ? undefined : fresh?.data, error: skip ? undefined : fresh?.error, loading: !skip && !fresh, reload: () => setNonce((n) => n + 1) };
}

export function UniversityPreview({ vocab, countries, fields, topics }: { vocab: Vocab | null; countries: string[]; fields: string[]; topics: string[] }) {
  const p = usePreview(vocab, countries, fields, topics);
  return (
    <section aria-label="Suggested universities" className="rounded-md border border-line bg-surface-2 p-3">
      <h3 className="text-sm font-medium text-fg">Suggested universities</h3>
      {p.skip && <p className="mt-1 text-sm text-muted">Pick a country or a field to see suggestions.</p>}
      {p.loading && <p role="status" className="mt-1 text-sm text-muted">Looking for universities...</p>}
      {p.error && <p role="alert" className="mt-1 text-sm text-danger">Could not load suggestions. You can still continue.</p>}
      {p.data && p.data.universities.length === 0 && <p className="mt-1 text-sm text-muted">No suggestions for these picks yet.</p>}
      {p.data && p.data.universities.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-2">
          {p.data.universities.map((u) => (
            <li key={u.id} className="rounded-full border border-line px-2 py-0.5 text-xs text-fg">{u.country ? `${u.name} (${u.country})` : u.name}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
