import { useState } from "react";
import { MultiSelect } from "../components/MultiSelect";
import { DiscoveryCard } from "./sources/DiscoveryCard";
import { TargetsCard } from "./sources/TargetsCard";
import { SafeLink } from "../components/SafeLink";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, Card, CheckField, Empty, ErrorBox, Loading, Pager, SelectField, TextField } from "../components/ui";
import { startCollection } from "../lib/collect";
import { ApiError } from "../lib/api";
import { progressLine, resultNumber, type Job } from "../lib/tasks";
import { useJob, useJobDone, useTasks } from "../lib/TasksProvider";
import { formatDateTime } from "../lib/format";
import { useApiQuery } from "../lib/hooks";
import type { Page } from "../lib/types";
import {
  CATEGORY_LABEL,
  KIND_LABEL,
  ORIGIN_LABEL,
  SOURCE_CATEGORIES,
  SOURCE_ORIGINS,
  confidenceLabel,
  type SourceCategory,
  type SourceOrigin,
  SOURCE_KINDS,
  createSource,
  deleteSource,
  describeSourceError,
  sourcesPath,
  updateSource,
  validateSource,
  type Source,
  type SourceInput,
  type SourceKind,
} from "../lib/sources";

const PAGE = 50;

interface FormState {
  url: string;
  kind: SourceKind;
  name: string;
  country: string;
  interval: string;
  enabled: boolean;
}

const EMPTY: FormState = { url: "", kind: "html", name: "", country: "", interval: "1440", enabled: true };

const toForm = (s: Source): FormState => ({
  url: s.url,
  kind: s.kind,
  name: s.name ?? "",
  country: s.country ?? "",
  interval: String(s.check_interval_minutes),
  enabled: s.enabled,
});

function toInput(f: FormState): SourceInput {
  return {
    url: f.url,
    kind: f.kind,
    name: f.name,
    country: f.country,
    enabled: f.enabled,
    check_interval_minutes: f.interval.trim() === "" ? Number.NaN : Number(f.interval),
  };
}

function runStatus(s: Source): { text: string; tone: "good" | "warn" | "bad" | "plain" } {
  if (!s.last_checked) return { text: "Never checked", tone: "plain" };
  if (s.fail_count > 0) return { text: `Failing (${s.fail_count} in a row)`, tone: "bad" };
  return { text: "OK", tone: "good" };
}

function collectSummary(job: Job): string {
  const added = resultNumber(job, "new") ?? 0;
  return added > 0 ? `Collection finished: ${added} new ${added === 1 ? "opportunity" : "opportunities"}.` : "Collection finished: nothing new.";
}

export function Sources() {
  const [kind, setKind] = useState("");
  const [categories, setCategories] = useState<string[]>([]);
  const [origins, setOrigins] = useState<string[]>([]);
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Source | "new" | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [starting, setStarting] = useState(false);
  const tasks = useTasks();
  const { active: collecting, last: lastRun } = useJob("collect");
  const running = starting || collecting !== undefined;

  const list = useApiQuery<Page<Source>>(sourcesPath({ kind: kind ? (kind as SourceKind) : undefined, category: categories as SourceCategory[], origin: origins as SourceOrigin[], limit: PAGE, offset }));

  async function toggle(s: Source) {
    setBusyId(s.id);
    setError("");
    try {
      await updateSource(s.id, { enabled: !s.enabled });
      list.reload();
    } catch (e) {
      setError(describeSourceError(e));
    } finally {
      setBusyId(null);
    }
  }

  async function remove(s: Source) {
    setBusyId(s.id);
    setError("");
    try {
      await deleteSource(s.id);
      setMessage(`Deleted "${s.name || s.url}".`);
      list.reload();
    } catch (e) {
      setError(describeSourceError(e));
    } finally {
      setBusyId(null);
    }
  }

  useJobDone("collect", () => list.reload());

  async function runNow() {
    setStarting(true);
    setError("");
    setMessage("");
    try {
      await startCollection();
      await tasks.refresh();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        await tasks.refresh();
        setError("A collection is already running. It is shown in the task list.");
      } else {
        setError(describeSourceError(e));
      }
    } finally {
      setStarting(false);
    }
  }

  function saved(text: string) {
    setEditing(null);
    setMessage(text);
    list.reload();
  }

  return (
    <div>
      <PageHeader
        eyebrow="Where listings come from"
        title="Sources"
        actions={
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => void runNow()} disabled={running}>{running ? "Collecting in the background..." : "Run collection now"}</Button>
            <Button variant="primary" onClick={() => { setEditing("new"); setMessage(""); }} disabled={editing === "new"}>Add source</Button>
          </div>
        }
      />
      <p className="mb-4 text-sm text-muted">These are the pages MrScholar checks for scholarships and research openings. Turn a source off to skip it without deleting it.</p>

      {editing && <SourceForm key={editing === "new" ? "new" : editing.id} source={editing === "new" ? null : editing} onCancel={() => setEditing(null)} onSaved={saved} />}

      <div aria-live="polite">
        {collecting && progressLine(collecting) && <p role="status" className="mb-3 text-sm">Collecting: {progressLine(collecting)}</p>}
        {!collecting && lastRun?.status === "done" && <p role="status" className="mb-3 text-sm">{collectSummary(lastRun)}</p>}
        {!collecting && lastRun?.status === "failed" && <p role="alert" className="mb-3 text-danger">Collection failed{lastRun.error ? `: ${lastRun.error}` : "."}</p>}
        {message && <p role="status" className="mb-3 text-sm">{message}</p>}
        {error && <p role="alert" className="mb-3 text-danger">{error}</p>}
      </div>

      <DiscoveryCard onStarted={list.reload} />
      <TargetsCard onChanged={list.reload} />

      <div className="mb-4 grid gap-3 sm:grid-cols-3" role="group" aria-label="Filter sources">
        <SelectField label="Type" value={kind} onChange={(v) => { setKind(v); setOffset(0); }} any="All types" options={SOURCE_KINDS.map((k) => ({ value: k, label: KIND_LABEL[k] }))} />
        <MultiSelect label="Category" placeholder="All categories" options={SOURCE_CATEGORIES.map((c) => ({ value: c, label: CATEGORY_LABEL[c] }))} value={categories} onChange={(v) => { setCategories(v); setOffset(0); }} />
        <MultiSelect label="Origin" placeholder="All origins" options={SOURCE_ORIGINS.map((o) => ({ value: o, label: ORIGIN_LABEL[o] }))} value={origins} onChange={(v) => { setOrigins(v); setOffset(0); }} />
      </div>

      {list.loading ? (
        <Loading what="Loading sources" />
      ) : list.error ? (
        <ErrorBox error={list.error} onRetry={list.reload} />
      ) : !list.data?.items.length ? (
        <Empty>{kind || categories.length || origins.length ? "No sources match these filters." : 'No sources yet. Press "Add source" to add a page.'}</Empty>
      ) : (
        <>
          <ul className="flex flex-col gap-3" aria-label="Sources">
            {list.data.items.map((s) => {
              const st = runStatus(s);
              const busy = busyId === s.id;
              return (
                <li key={s.id} className="rounded-lg border border-line bg-surface p-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-semibold break-words">{s.name || s.url}</p>
                      <p className="text-sm break-all"><SafeLink href={s.url}>{s.url}</SafeLink></p>
                    </div>
                    <CheckField label={`Enabled${s.name ? `: ${s.name}` : ""}`} checked={s.enabled} onChange={() => void toggle(s)} />
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                    <Badge>{KIND_LABEL[s.kind]}</Badge>
                    {s.category && <Badge tone="gold">{CATEGORY_LABEL[s.category] ?? s.category}</Badge>}
                    {s.origin ? <Badge>{ORIGIN_LABEL[s.origin] ?? s.origin}</Badge> : s.is_default && <Badge>Built-in</Badge>}
                    {confidenceLabel(s.confidence) && <span title="How sure MrScholar is that this page is useful">Confidence {confidenceLabel(s.confidence)}</span>}
                    {!s.enabled && <Badge tone="warn">Off</Badge>}
                    <Badge tone={st.tone}>{st.text}</Badge>
                    {s.country && <span>{s.country}</span>}
                    <span>Last checked: {s.last_checked ? formatDateTime(s.last_checked) : "never"}</span>
                    {s.last_success && <span>Last success: {formatDateTime(s.last_success)}</span>}
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <Button disabled={busy} onClick={() => { setEditing(s); setMessage(""); }} aria-label={`Edit ${s.name || s.url}`}>Edit</Button>
                    <ConfirmDialog
                      trigger={<Button variant="danger" disabled={busy} aria-label={`Delete ${s.name || s.url}`}>Delete</Button>}
                      title="Delete this source?"
                      description={`${s.name || s.url}${s.is_default ? " is a built-in source. It" : ""} will stop being checked for listings.`}
                      confirmLabel="Delete"
                      onConfirm={() => void remove(s)}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
          <Pager total={list.data.total} limit={PAGE} offset={offset} onChange={setOffset} />
        </>
      )}
    </div>
  );
}

function SourceForm({ source, onCancel, onSaved }: { source: Source | null; onCancel: () => void; onSaved: (message: string) => void }) {
  const [f, setF] = useState<FormState>(source ? toForm(source) : EMPTY);
  const [busy, setBusy] = useState(false);
  const [serverError, setServerError] = useState("");
  const [touched, setTouched] = useState(false);
  const errors = validateSource(toInput(f));
  const show = touched ? errors : {};
  const set = <K extends keyof FormState>(k: K, v: FormState[K]) => setF((cur) => ({ ...cur, [k]: v }));

  async function submit() {
    setTouched(true);
    setServerError("");
    if (Object.keys(errors).length) return;
    setBusy(true);
    try {
      const input = toInput(f);
      if (source) await updateSource(source.id, input);
      else await createSource(input);
      onSaved(source ? "Source saved." : "Source added.");
    } catch (e) {
      setServerError(describeSourceError(e));
      setBusy(false);
    }
  }

  return (
    <Card className="mb-4">
      <form aria-label={source ? "Edit source" : "Add source"} noValidate className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (!busy) void submit(); }}>
        <h2 className="text-lg font-semibold sm:col-span-2">{source ? "Edit source" : "Add source"}</h2>
        <div className="sm:col-span-2">
          <TextField label="Page address (URL)" value={f.url} onChange={(v) => set("url", v)} placeholder="https://example.org/scholarships" hint="Must start with http:// or https://" />
          {show.url && <p role="alert" className="text-sm text-danger">{show.url}</p>}
        </div>
        <TextField label="Name (optional)" value={f.name} onChange={(v) => set("name", v)} />
        <SelectField label="Type" value={f.kind} onChange={(v) => set("kind", v as SourceKind)} any={null} options={SOURCE_KINDS.map((k) => ({ value: k, label: KIND_LABEL[k] }))} />
        <TextField label="Country (optional)" value={f.country} onChange={(v) => set("country", v)} />
        <div>
          <TextField label="Check every (minutes)" type="number" value={f.interval} onChange={(v) => set("interval", v)} hint="5 to 525600. 1440 is once a day." />
          {show.check_interval_minutes && <p role="alert" className="text-sm text-danger">{show.check_interval_minutes}</p>}
        </div>
        {(show.name || show.country) && <p role="alert" className="text-sm text-danger sm:col-span-2">{show.name ?? show.country}</p>}
        <div className="sm:col-span-2"><CheckField label="Enabled" checked={f.enabled} onChange={(v) => set("enabled", v)} /></div>
        {serverError && <p role="alert" className="text-danger sm:col-span-2">{serverError}</p>}
        <div className="flex gap-2 sm:col-span-2">
          <Button type="submit" variant="primary" disabled={busy}>{busy ? "Saving..." : "Save"}</Button>
          <Button onClick={onCancel} disabled={busy}>Cancel</Button>
        </div>
      </form>
    </Card>
  );
}
