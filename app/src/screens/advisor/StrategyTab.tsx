import { useState } from "react";
import { Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { Card, Empty } from "../../components/ui";
import { MAX_NOTES, NotConfiguredError, strategy, type AdvisorDocument, type Readiness } from "../../lib/advisor";
import { errorText, useDocuments, type OnNavigate, type OpenSource } from "./common";
import { ReadinessNote } from "./Readiness";
import { DocList } from "./DocList";
import { DocumentView } from "./DocumentView";

export function GeneratingSkeleton({ label }: { label: string }) {
  return (
    <Card>
      <div role="status" className="space-y-2">
        <span className="text-sm text-muted">{label}</span>
        <Skeleton className="h-5 w-1/3" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-11/12" />
        <Skeleton className="h-4 w-4/5" />
      </div>
    </Card>
  );
}

export function StrategyTab({ onNotConfigured, onOpenSource, onNavigate, onReadiness }: { onNotConfigured: () => void; onOpenSource?: OpenSource; onNavigate?: OnNavigate; onReadiness?: (r: Readiness) => void }) {
  const docs = useDocuments("strategy");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const current = docs.docs.find((d) => d.id === selected) ?? null;

  async function run() {
    setBusy(true);
    setError("");
    try {
      const d = await strategy(notes);
      docs.upsert(d);
      if (d.readiness) onReadiness?.(d.readiness);
      setSelected(d.id);
    } catch (e) {
      if (e instanceof NotConfiguredError) onNotConfigured();
      else setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)] xl:grid-cols-[18rem_minmax(0,1fr)]">
      <aside className="order-2 lg:order-1">
        <DocList title="Past strategies" docs={docs.docs} loading={docs.loading} error={docs.error} selectedId={selected} emptyText="No strategies yet. Generate your first one."
          onSelect={(d: AdvisorDocument) => setSelected(d.id)} onRetry={docs.reload} />
      </aside>
      <div className="order-1 min-w-0 space-y-3 lg:order-2">
        <Card>
          <p className="mb-3 text-sm text-muted">Get an application strategy based on your profile and tracked applications. Each one is saved to your history.</p>
          <Textarea aria-label="Notes for the strategy (optional)" className="mb-3 min-h-20" maxLength={MAX_NOTES} value={notes} placeholder="Optional notes: goals, limits, deadlines you care about."
            onChange={(e) => setNotes(e.target.value)} />
          <Button type="button" disabled={busy} onClick={() => void run()}><Wand2 aria-hidden />{busy ? "Working..." : "Generate strategy"}</Button>
          {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
        </Card>
        {busy ? <GeneratingSkeleton label="Writing your strategy..." /> : current ? <DocumentView key={current.id} doc={current} onUpdated={docs.upsert}
          onDeleted={(id) => { docs.remove(id); setSelected(null); }} onOpenSource={onOpenSource} /> : <Empty>Generate a strategy or pick one from your history.</Empty>}
        {!busy && current && <ReadinessNote readiness={current.readiness ?? undefined} onNavigate={onNavigate} />}
      </div>
    </div>
  );
}
