import { useState } from "react";
import { apiFetch, apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { formatDate, label } from "../lib/format";
import { STAGES, type Application, type ApplicationStage, type Opportunity, type Page } from "../lib/types";
import { DownloadButton } from "../components/DownloadButton";
import { Button, Card, Empty, ErrorBox, Loading, PageTitle, TextField } from "../components/ui";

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

  return (
    <li className="rounded-lg border border-line bg-surface p-3">
      <button type="button" className="text-left font-semibold break-words underline-offset-2 hover:underline" onClick={() => onOpen(app.opportunity_id)}>
        {title}
      </button>
      <div className="mt-2 flex flex-col gap-1">
        <label className="text-xs text-muted" htmlFor={`stage-${app.id}`}>Stage</label>
        <select
          id={`stage-${app.id}`}
          className="min-h-9 rounded-md border border-line bg-surface px-2 text-sm"
          value={app.stage}
          onChange={(e) => void patch({ stage: e.target.value as ApplicationStage })}
        >
          {STAGES.map((s) => (
            <option key={s} value={s}>{label(s)}</option>
          ))}
        </select>
      </div>
      <fieldset className="mt-2">
        <legend className="text-xs text-muted">Steps</legend>
        <ul className="space-y-1">
          {app.steps.map((s, i) => (
            <li key={i}>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="size-4 accent-accent" checked={s.done} onChange={(e) => void patch({ steps: app.steps.map((x, j) => (j === i ? { ...x, done: e.target.checked } : x)) })} />
                <span className={s.done ? "line-through text-muted" : ""}>{s.title}{s.due ? ` (${formatDate(s.due)})` : ""}</span>
              </label>
            </li>
          ))}
        </ul>
        <form
          className="mt-1 flex items-end gap-2"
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
        <fieldset className="mt-2">
          <legend className="text-xs text-muted">Documents</legend>
          <ul>
            {app.documents.map((d, i) => (
              <li key={i}>
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" className="size-4 accent-accent" checked={d.done} onChange={(e) => void patch({ documents: app.documents.map((x, j) => (j === i ? { ...x, done: e.target.checked } : x)) })} />
                  {d.name}
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
      <div className="mt-2">
        <TextField label="Notes" value={notes} onChange={setNotes} />
        {notes !== (app.notes ?? "") && <Button className="mt-1" onClick={() => void patch({ notes })}>Save notes</Button>}
      </div>
      <Button variant="danger" className="mt-3" onClick={() => void remove()}>Remove from tracker</Button>
    </li>
  );
}

export function Tracker({ onOpen }: { onOpen: (id: number) => void }) {
  const apps = useApiQuery<Page<Application>>("/applications?limit=200");
  const opps = useApiQuery<Page<Opportunity>>("/opportunities?limit=200");
  const [error, setError] = useState<Error | null>(null);
  const titles = new Map((opps.data?.items ?? []).map((o) => [o.id, o.title]));

  return (
    <div>
      <PageTitle
        actions={
          <span className="flex flex-wrap items-center gap-2">
            <DownloadButton path="/export/applications.csv" fallbackName="applications.csv">Export CSV</DownloadButton>
            <DownloadButton path="/export/deadlines.ics?scope=tracked" fallbackName="deadlines.ics">Deadlines calendar (.ics)</DownloadButton>
            <DownloadButton path="/export/deadlines.ics?scope=all" fallbackName="deadlines-all.ics">All deadlines (.ics)</DownloadButton>
          </span>
        }
      >
        Application tracker
      </PageTitle>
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
                <Card className="bg-surface-2">
                  <h2 className="mb-2 text-lg font-semibold">
                    {label(stage)} <span className="text-sm font-normal text-muted">({items.length})</span>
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
    </div>
  );
}
