import { useState } from "react";
import { X } from "lucide-react";
import { Badge as ShBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { MultiSelect } from "../../components/MultiSelect";
import { apiJson } from "../../lib/api";
import { jsonInit, useApiQuery } from "../../lib/hooks";
import type { Page } from "../../lib/types";

interface UniversityBrief {
  id: number;
  name: string;
  country: string | null;
  city: string | null;
  tier: string | null;
}
interface Targets {
  ids: number[];
  universities: UniversityBrief[];
  auto: boolean;
}

export function TargetsCard({ onChanged }: { onChanged: () => void }) {
  const targets = useApiQuery<Targets>("/targets/universities");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Only fetched once the user starts editing.
  const all = useApiQuery<Page<UniversityBrief>>(editing ? "/universities?limit=200" : null);

  async function save(ids: number[]) {
    setBusy(true);
    setError("");
    try {
      await apiJson("/targets/universities", jsonInit("PUT", { ids }));
      setEditing(false);
      targets.reload();
      onChanged();
    } catch {
      setError("Could not save the target universities. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const current = targets.data?.universities ?? [];
  const options = (all.data?.items ?? []).map((u) => ({ value: String(u.id), label: u.name, group: u.country ?? undefined }));
  // Keep currently selected universities selectable even if the list did not include them.
  for (const u of current) if (!options.some((o) => o.value === String(u.id))) options.push({ value: String(u.id), label: u.name, group: u.country ?? undefined });

  return (
    <Card className="mb-4 gap-3 border-line py-4" aria-label="Target universities">
      <CardHeader className="px-4">
        <CardTitle className="text-lg">Target universities</CardTitle>
        <CardDescription className="text-muted">Discovery looks at these universities.</CardDescription>
        <CardAction>
          {!editing && targets.data && (
            <Button variant="outline" onClick={() => { setDraft(targets.data!.ids.map(String)); setEditing(true); setError(""); }}>
              Edit targets
            </Button>
          )}
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-3 px-4">
        {targets.loading && <p role="status" className="text-sm text-muted">Loading target universities...</p>}
        {targets.error && (
          <p role="alert" className="text-sm text-danger">
            Could not load the target universities. <Button variant="outline" size="sm" onClick={targets.reload}>Try again</Button>
          </p>
        )}
        {targets.data && !editing && (
          current.length === 0 ? (
            <p className="text-sm text-muted">No target universities yet. Press "Edit targets" to choose some.</p>
          ) : (
            <>
              {targets.data.auto && (
                <p className="text-sm text-muted"><ShBadge variant="goldSoft">Auto</ShBadge> Chosen for you from your profile. Edit the list to take control.</p>
              )}
              <ul className="flex flex-wrap gap-2" aria-label="Current targets">
                {current.map((u) => (
                  <li key={u.id}>
                    <ShBadge variant="secondary" className="gap-1 border-line py-1 text-fg">
                      {u.name}{u.country ? ` (${u.country})` : ""}
                      <button
                        type="button"
                        disabled={busy}
                        aria-label={`Remove ${u.name}`}
                        className="rounded-sm p-0.5 hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-1"
                        onClick={() => void save(targets.data!.ids.filter((i) => i !== u.id))}
                      >
                        <X className="size-3" aria-hidden="true" />
                      </button>
                    </ShBadge>
                  </li>
                ))}
              </ul>
            </>
          )
        )}
        {editing && (
          <div className="space-y-3">
            {all.loading && <p role="status" className="text-sm text-muted">Loading universities...</p>}
            {all.error && <p role="alert" className="text-sm text-danger">Could not load the universities list.</p>}
            <MultiSelect label="Universities" options={options} value={draft} onChange={setDraft} max={200} placeholder="Search universities" />
            <div className="flex gap-2">
              <Button variant="default" disabled={busy} onClick={() => void save(draft.map(Number))}>{busy ? "Saving..." : "Save targets"}</Button>
              <Button variant="outline" disabled={busy} onClick={() => setEditing(false)}>Cancel</Button>
            </div>
          </div>
        )}
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      </CardContent>
    </Card>
  );
}
