import { useMemo, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { cn } from "@/lib/utils";
import { useApiQuery } from "../lib/hooks";
import { label, nextDeadline } from "../lib/format";
import { bulkRemove, bulkSetStage } from "../lib/tracking";
import { STAGES, type Application, type ApplicationStage, type Opportunity, type Page } from "../lib/types";
import { DownloadButton } from "../components/DownloadButton";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Button, Empty, ErrorBox, Loading } from "../components/ui";
import { SelectionBar } from "./opportunities/SelectionBar";
import { PageShell, PageHeader } from "./parts";
import { AddDialog } from "./tracker/AddDialog";
import { TrackerRow } from "./tracker/TrackerRow";

/** Soonest deadline first; applications without a dated deadline last. */
function byDeadline(opps: Map<number, Opportunity>) {
  return (a: Application, b: Application) => {
    const da = nextDeadline(opps.get(a.opportunity_id)?.deadlines ?? []) ?? "9999";
    const db = nextDeadline(opps.get(b.opportunity_id)?.deadlines ?? []) ?? "9999";
    return da.localeCompare(db);
  };
}

export function Tracker({ onOpen }: { onOpen: (id: number) => void }) {
  const apps = useApiQuery<Page<Application>>("/applications?limit=200");
  const opps = useApiQuery<Page<Opportunity>>("/opportunities?limit=200");
  const [error, setError] = useState<Error | null>(null);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [stageFilter, setStageFilter] = useState<ApplicationStage | "all">("all");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);

  const oppById = useMemo(() => new Map((opps.data?.items ?? []).map((o) => [o.id, o])), [opps.data]);
  const items = useMemo(() => [...(apps.data?.items ?? [])].sort(byDeadline(oppById)), [apps.data, oppById]);
  const trackedIds = useMemo(() => new Set(items.map((a) => a.opportunity_id)), [items]);
  const counts = (s: ApplicationStage) => items.filter((a) => a.stage === s).length;
  const visibleStages = STAGES.filter((s) => (stageFilter === "all" || stageFilter === s) && counts(s) > 0);

  const toggle = (id: number, on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });
  const toggleMany = (ids: number[], on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      ids.forEach((id) => (on ? n.add(id) : n.delete(id)));
      return n;
    });
  const reloadAll = () => { apps.reload(); opps.reload(); };

  async function moveSelected(stage: ApplicationStage) {
    setBusy(true);
    setNotice(null);
    const r = await bulkSetStage([...selected], stage);
    setBusy(false);
    setSelected(new Set(r.failedIds));
    setNotice({ ok: r.failed === 0, text: `${r.ok} moved to ${label(stage)}${r.failed ? `, ${r.failed} failed` : ""}` });
    apps.reload();
  }
  async function removeSelected() {
    setBusy(true);
    setNotice(null);
    const r = await bulkRemove([...selected]);
    setBusy(false);
    setSelected(new Set(r.failedIds));
    setNotice({ ok: r.failed === 0, text: `${r.ok} removed${r.failed ? `, ${r.failed} failed` : ""}` });
    apps.reload();
  }

  return (
    <PageShell className="max-w-5xl">
      <PageHeader
        eyebrow="Tracker"
        title="Application tracker"
        subtitle="Follow every application from interested to decision. Select several to move or remove them together."
        actions={
          <>
            <Button variant="primary" onClick={() => setAdding(true)}><Plus aria-hidden="true" />Add opportunities</Button>
            <DownloadButton path="/export/applications.csv" fallbackName="applications.csv">Export CSV</DownloadButton>
            <DownloadButton path="/export/deadlines.ics?scope=tracked" fallbackName="deadlines.ics">Deadlines calendar (.ics)</DownloadButton>
            <DownloadButton path="/export/deadlines.ics?scope=all" fallbackName="deadlines-all.ics">All deadlines (.ics)</DownloadButton>
          </>
        }
      />
      {apps.loading && <Loading what="Loading your tracker" />}
      {apps.error && <ErrorBox error={apps.error} onRetry={apps.reload} />}
      {error && <ErrorBox error={error} />}
      {notice && <p role={notice.ok ? "status" : "alert"} className={notice.ok ? "text-sm text-success" : "text-sm text-danger"}>{notice.text}</p>}
      {apps.data && items.length === 0 && (
        <Empty>
          <span className="mb-3 block">You are not tracking any application yet. Add several at once, or open an opportunity and choose Track this application.</span>
          <Button variant="primary" onClick={() => setAdding(true)}><Plus aria-hidden="true" />Add opportunities</Button>
        </Empty>
      )}
      {items.length > 0 && (
        <>
          <div role="group" aria-label="Filter by stage" className="flex flex-wrap gap-2">
            {(["all", ...STAGES] as const).map((s) => {
              const n = s === "all" ? items.length : counts(s);
              const on = stageFilter === s;
              return (
                <button
                  key={s}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setStageFilter(s)}
                  className={cn(
                    "inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50",
                    on ? "border-accent bg-accent-soft font-medium text-fg" : "border-line text-muted hover:bg-surface-2 hover:text-fg",
                  )}
                >
                  {s === "all" ? "All" : label(s)}
                  <span className="font-mono text-xs">{n}</span>
                </button>
              );
            })}
          </div>
          {visibleStages.length === 0 && <Empty>Nothing in this stage.</Empty>}
          {visibleStages.map((stage) => {
            const rows = items.filter((a) => a.stage === stage);
            const ids = rows.map((a) => a.id);
            const all = ids.every((id) => selected.has(id));
            return (
              <section key={stage} aria-label={label(stage)} className="flex flex-col gap-2">
                <h2 className="flex items-center gap-2 text-base font-semibold">
                  <Checkbox aria-label={`Select all in ${label(stage)}`} className="border-border" checked={all} onCheckedChange={(v) => toggleMany(ids, v === true)} />
                  {label(stage)}
                  <span className="rounded-sm border border-line px-1.5 font-mono text-xs text-muted">{rows.length}</span>
                </h2>
                <ul className="flex flex-col gap-2">
                  {rows.map((a) => (
                    <TrackerRow key={a.id} app={a} opp={oppById.get(a.opportunity_id)} selected={selected.has(a.id)} onToggle={toggle} onOpen={onOpen} onChanged={apps.reload} onError={setError} />
                  ))}
                </ul>
              </section>
            );
          })}
        </>
      )}
      <SelectionBar count={selected.size}>
        <div role="group" aria-label="Move selected to" className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-muted">Move to</span>
          {STAGES.map((s) => (
            <Button key={s} className="min-h-8 px-2 text-xs" disabled={busy} onClick={() => void moveSelected(s)}>{label(s)}</Button>
          ))}
        </div>
        <ConfirmDialog
          trigger={<Button variant="danger" disabled={busy}><Trash2 aria-hidden="true" />Remove selected ({selected.size})</Button>}
          title={`Remove ${selected.size} from tracker?`}
          description="The selected applications, with their steps and notes, will be removed from your tracker. The opportunities themselves stay."
          confirmLabel="Remove"
          onConfirm={() => void removeSelected()}
        />
        <Button disabled={busy} onClick={() => setSelected(new Set())}>Clear</Button>
      </SelectionBar>
      <AddDialog open={adding} onOpenChange={setAdding} trackedIds={trackedIds} onAdded={reloadAll} />
    </PageShell>
  );
}
