import { useEffect, useId, useState } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiJson } from "../../lib/api";
import { buildQuery } from "../../lib/choices";
import type { Opportunity, Page, Professor } from "../../lib/types";

export type TargetKind = "none" | "opportunity" | "professor" | "university";
export interface Target { kind: Exclude<TargetKind, "none">; id: number; label: string }

interface Hit { id: number; label: string }
const LIMIT = 8;
const DEBOUNCE_MS = 250;

async function search(kind: Target["kind"], q: string): Promise<Hit[]> {
  const query = q.trim().slice(0, 100);
  if (kind === "opportunity") {
    const p = await apiJson<Page<Opportunity>>(`/opportunities${buildQuery({ limit: LIMIT, q: query })}`);
    return p.items.map((o) => ({ id: o.id, label: o.title }));
  }
  if (kind === "professor") {
    const p = await apiJson<Page<Professor>>(`/professors${buildQuery({ limit: LIMIT, q: query })}`);
    return p.items.map((x) => ({ id: x.id, label: x.name }));
  }
  const hits = await apiJson<{ id: number; name: string; country: string | null }[]>(`/universities/search${buildQuery({ q: query, limit: LIMIT })}`);
  return hits.map((u) => ({ id: u.id, label: u.country ? `${u.name} (${u.country})` : u.name }));
}

export const SELECT_CLASS = "h-9 w-full rounded-lg border border-border bg-transparent px-3 text-sm focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

/** Optional target for the SOP: an opportunity, professor or university, found by typing part of its name. */
export function TargetPicker({ value, onChange }: { value: Target | null; onChange: (t: Target | null) => void }) {
  const id = useId();
  const [kind, setKind] = useState<TargetKind>("none");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (kind === "none" || value) return;
    let gone = false;
    const t = setTimeout(() => {
      setLoading(true);
      search(kind, q)
        .then((h) => {
          if (gone) return;
          setHits(h);
          setFailed(false);
        })
        .catch(() => !gone && setFailed(true))
        .finally(() => !gone && setLoading(false));
    }, DEBOUNCE_MS);
    return () => {
      gone = true;
      clearTimeout(t);
    };
  }, [kind, q, value]);

  function changeKind(k: TargetKind) {
    setKind(k);
    setQ("");
    setHits([]);
    onChange(null);
  }

  return (
    <fieldset className="space-y-2">
      <legend className="mb-1 text-sm font-medium">Target (optional)</legend>
      <div className="flex flex-wrap gap-2">
        <div className="min-w-40 flex-1 space-y-1.5">
          <Label htmlFor={`${id}-kind`}>Target type</Label>
          <select id={`${id}-kind`} className={SELECT_CLASS} value={kind} onChange={(e) => changeKind(e.target.value as TargetKind)}>
            <option value="none">General (no target)</option>
            <option value="opportunity">Opportunity</option>
            <option value="professor">Professor</option>
            <option value="university">University</option>
          </select>
        </div>
        {kind !== "none" && (
          <div className="min-w-56 flex-[2] space-y-1.5">
            <Label htmlFor={`${id}-q`}>Search {kind}s by name</Label>
            {value ? (
              <div className="flex items-center gap-2 rounded-lg border border-line bg-surface-2 px-3 py-1.5 text-sm">
                <span className="min-w-0 flex-1 truncate" data-testid="target-chosen">{value.label}</span>
                <Button type="button" variant="ghost" size="icon-sm" aria-label="Clear target" onClick={() => onChange(null)}><X aria-hidden /></Button>
              </div>
            ) : (
              <Input id={`${id}-q`} value={q} maxLength={100} placeholder="Type to search" onChange={(e) => setQ(e.target.value)} />
            )}
          </div>
        )}
      </div>
      {kind !== "none" && !value && (
        <div aria-live="polite">
          {failed ? <p className="text-sm text-danger">Search failed. Try again.</p> : loading ? <p className="text-sm text-muted">Searching...</p> : hits.length === 0 ? <p className="text-sm text-muted">No matches.</p> : (
            <ul aria-label="Matches" className="max-h-48 space-y-1 overflow-y-auto">
              {hits.map((h) => (
                <li key={h.id}>
                  <button type="button" className="w-full truncate rounded-md border border-line bg-surface px-3 py-1.5 text-left text-sm hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                    onClick={() => onChange({ kind: kind as Target["kind"], id: h.id, label: h.label })}>{h.label}</button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </fieldset>
  );
}
