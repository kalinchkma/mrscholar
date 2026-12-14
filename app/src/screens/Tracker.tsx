import { useId, useState } from "react";
import { apiFetch, apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { formatDate, label } from "../lib/format";
import { STAGES, type Application, type ApplicationStage, type Opportunity, type Page } from "../lib/types";
import { DownloadButton } from "../components/DownloadButton";
import { Trash2 } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Badge, Button, Card, Empty, ErrorBox, Loading, SelectField, TextField } from "../components/ui";
import { PageShell, PageHeader } from "./parts";
import { ConfirmDialog } from "../components/ConfirmDialog";

function AppCard({
  app,
  title,
  onOpen,
  onChanged,
  onError,
}: {
  app: Application;
  title: string;
  onOpen: (id: number) => void;
  onChanged: () => void;
  onError: (e: Error) => void;
}) {
  const [newStep, setNewStep] = useState("");
  const [notes, setNotes] = useState(app.notes ?? "");
  const uid = useId();

  async function patch(body: Partial<Pick<Application, "stage" | "notes" | "steps" | "documents">>) {
    try {
      await apiJson<Application>(`/applications/${app.id}`, jsonInit("PATCH", body));
      onChanged();
    } catch (e) {
      onError(e instanceof Error ? e : new Error(String(e)));
    }
  }
  async function remove() {
    const res = await apiFetch(`/applications/${app.id}`, { method: "DELETE" });
    if (res.ok) onChanged();
    else onError(new Error(`Delete failed: HTTP ${res.status}`));
  }

  const done = app.steps.filter((x) => x.done).length;
  return (
    <li className="list-none rounded-lg border border-line bg-surface p-3 shadow-xs">
      <button type="button" className="text-left font-semibold break-words underline-offset-2 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none" onClick={() => onOpen(app.opportunity_id)}>
        {title}
      </button>
      {app.steps.length > 0 && <p className="mt-0.5 text-xs text-muted">{done} of {app.steps.length} steps done</p>}
      <div className="mt-3">
        <SelectField label="Stage" value={app.stage} onChange={(v) => void patch({ stage: v as ApplicationStage })} any={null} options={STAGES.map((s) => ({ value: s, label: label(s) }))} />
      </div>
      <fieldset className="mt-3">
        <legend className="mb-1 text-xs font-medium text-muted">Steps</legend>
        <ul className="space-y-1">
          {app.steps.map((s, i) => (
            <li key={i} className="flex items-center gap-2">
              <Checkbox id={`${uid}-s${i}`} className="border-border" checked={s.done} onCheckedChange={(v) => void patch({ steps: app.steps.map((x, j) => (j === i ? { ...x, done: v === true } : x)) })} />
              <Label htmlFor={`${uid}-s${i}`} className={s.done ? "font-normal text-muted line-through" : "font-normal"}>{s.title}{s.due ? ` (${formatDate(s.due)})` : ""}</Label>
            </li>
          ))}
        </ul>
        <form
          className="mt-2 flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!newStep.trim()) return;
            void patch({ steps: [...app.steps, { title: newStep.trim(), done: false, due: null }] });
            setNewStep("");
          }}
        >
          <div className="flex-1"><TextField label="Add a step" value={newStep} onChange={setNewStep} /></div>
          <Button type="submit" disabled={!newStep.trim()}>Add</Button>
        </form>
      </fieldset>
      {app.documents.length > 0 && (
        <fieldset className="mt-3">
          <legend className="mb-1 text-xs font-medium text-muted">Documents</legend>
          <ul className="space-y-1">
            {app.documents.map((d, i) => (
              <li key={i} className="flex items-center gap-2">
                <Checkbox id={`${uid}-d${i}`} className="border-border" checked={d.done} onCheckedChange={(v) => void patch({ documents: app.documents.map((x, j) => (j === i ? { ...x, done: v === true } : x)) })} />
                <Label htmlFor={`${uid}-d${i}`} className="font-normal">{d.name}</Label>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
      <div className="mt-3">
        <TextField label="Notes" value={notes} onChange={setNotes} />
        {notes !== (app.notes ?? "") && <Button className="mt-2" onClick={() => void patch({ notes })}>Save notes</Button>}
      </div>
      <Separator className="my-3" />
      <ConfirmDialog
        trigger={<Button variant="danger"><Trash2 aria-hidden="true" />Remove from tracker</Button>}
        title="Remove from tracker?"
        description={`"${title}" and its steps and notes will be removed from your tracker.`}
        confirmLabel="Remove"
        onConfirm={() => void remove()}
      />
    </li>
  );
}

export function Tracker({ onOpen }: { onOpen: (id: number) => void }) {
  const apps = useApiQuery<Page<Application>>("/applications?limit=200");
  const opps = useApiQuery<Page<Opportunity>>("/opportunities?limit=200");
  const [error, setError] = useState<Error | null>(null);
  const titles = new Map((opps.data?.items ?? []).map((o) => [o.id, o.title]));

  return (
    <PageShell className="max-w-7xl">
      <PageHeader
        eyebrow="Tracker"
        title="Application tracker"
        subtitle="Follow every application from interested to decision. Steps and notes are saved as you go."
        actions={
          <>
            <DownloadButton path="/export/applications.csv" fallbackName="applications.csv">Export CSV</DownloadButton>
            <DownloadButton path="/export/deadlines.ics?scope=tracked" fallbackName="deadlines.ics">Deadlines calendar (.ics)</DownloadButton>
            <DownloadButton path="/export/deadlines.ics?scope=all" fallbackName="deadlines-all.ics">All deadlines (.ics)</DownloadButton>
          </>
        }
      />
      {apps.loading && <Loading />}
      {apps.error && <ErrorBox error={apps.error} onRetry={apps.reload} />}
      {error && <ErrorBox error={error} />}
      {apps.data && apps.data.items.length === 0 && <Empty>You are not tracking any application yet. Open an opportunity and choose Track this application.</Empty>}
      {apps.data && apps.data.items.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {STAGES.map((stage) => {
            const items = apps.data!.items.filter((a) => a.stage === stage);
            return (
              <section key={stage} aria-label={label(stage)}>
                <Card className="h-full bg-surface-2">
                  <h2 className="mb-3 flex items-center justify-between text-base font-semibold">
                    {label(stage)} <Badge>{items.length}</Badge>
                  </h2>
                  {items.length === 0 ? (
                    <p className="text-sm text-muted">Nothing here.</p>
                  ) : (
                    <ul className="space-y-3">
                      {items.map((a) => (
                        <AppCard key={a.id} app={a} title={titles.get(a.opportunity_id) ?? `Opportunity #${a.opportunity_id}`} onOpen={onOpen} onChanged={apps.reload} onError={setError} />
                      ))}
                    </ul>
                  )}
                </Card>
              </section>
            );
          })}
        </div>
      )}
    </PageShell>
  );
}
