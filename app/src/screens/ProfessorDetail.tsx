import { useState } from "react";
import { apiJson } from "../lib/api";
import { progressLine, resultNumber, type JobStarted } from "../lib/tasks";
import { useJob, useJobDone, useTasks } from "../lib/TasksProvider";
import { formatDate, formatDateTime, label } from "../lib/format";
import { jsonInit, useApiQuery } from "../lib/hooks";
import { ACCEPTING_LABEL, scanErrorMessage } from "../lib/professors";
import { enumOptions, facetOptions, mergeOptions } from "../lib/choices";
import { professorPatchBody } from "../lib/peopleOptions";
import { topicOptions } from "../lib/vocab";
import { MultiSelect } from "@/components/MultiSelect";
import { SearchSelect } from "@/components/SearchSelect";
import { useProfessorFacets, useVocabData, useVocabOptions } from "./professors/useChoices";
import type { DraftOut, OutreachEmail, Page, Paper, Professor, Signal } from "../lib/types";
import { DraftStarter, EmailEditor } from "../components/EmailDraft";
import { SafeLink } from "../components/SafeLink";
import { ArrowLeft, BookOpen, Building2, Mail, Quote, Users } from "lucide-react";
import { Badge, Button, Card, Empty, ErrorBox, Loading, TextField } from "../components/ui";
import { InlineError, MetaItem, PageHeader, PageShell } from "./parts";

export function ProfessorDetail({ id, onBack }: { id: number; onBack: () => void }) {
  const prof = useApiQuery<Professor>(`/professors/${id}`);
  if (prof.loading) return <Loading what="Loading professor" />;
  if (prof.error || !prof.data) return <ErrorBox error={prof.error ?? new Error("Not found")} onRetry={prof.reload} />;
  return <Body professor={prof.data} reload={prof.reload} onBack={onBack} />;
}

function Body({ professor, reload, onBack }: { professor: Professor; reload: () => void; onBack: () => void }) {
  const papers = useApiQuery<Page<Paper>>(`/professors/${professor.id}/papers?limit=10`);
  const signals = useApiQuery<Page<Signal>>(`/professors/${professor.id}/signals?limit=50`);
  const emails = useApiQuery<Page<OutreachEmail>>(`/outreach-emails?professor_id=${professor.id}&limit=50`);
  const [openEmail, setOpenEmail] = useState<OutreachEmail | null>(null);
  const [drafting, setDrafting] = useState(false);
  const acc = ACCEPTING_LABEL[professor.accepting_status];

  return (
    <PageShell>
      <div>
        <Button onClick={onBack}><ArrowLeft aria-hidden="true" />Back to professors</Button>
      </div>
      <PageHeader title={professor.name} />
      <Card>
        <MetaItem icon={Building2} className="text-sm">{[professor.position, professor.department, professor.lab_name].filter(Boolean).join(" - ") || "No details"}</MetaItem>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Badge tone={acc.tone}>{acc.text}</Badge>
          {professor.citations != null && <span className="text-sm">{professor.citations.toLocaleString()} citations</span>}
          {professor.h_index != null && <span className="text-sm">h-index {professor.h_index}</span>}
        </div>
        {professor.topics.length > 0 && (
          <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Topics">
            {professor.topics.map((t) => (
              <li key={t}><Badge>{t}</Badge></li>
            ))}
          </ul>
        )}
      </Card>

      <ContactForm professor={professor} onSaved={reload} />

      <section aria-labelledby="papers-h">
        <h2 id="papers-h" className="mb-2 flex items-center gap-2 text-base font-semibold"><BookOpen className="size-4 text-muted" aria-hidden="true" />Recent papers</h2>
        {papers.loading ? <Loading what="Loading papers" /> : papers.error ? <ErrorBox error={papers.error} onRetry={papers.reload} /> : !papers.data?.items.length ? (
          <Empty>No papers collected yet.</Empty>
        ) : (
          <ul className="space-y-2">
            {papers.data.items.map((p) => (
              <li key={p.id} className="rounded-lg border border-line bg-surface p-3 shadow-xs">
                <p className="font-medium break-words">{p.title}</p>
                <p className="text-sm text-muted">
                  {[p.venue, p.year].filter(Boolean).join(", ")}
                  {p.citations != null ? ` - ${p.citations} citations` : ""}
                </p>
                {p.doi && (
                  <p className="text-sm">
                    <SafeLink href={/^https?:\/\//i.test(p.doi) ? p.doi : `https://doi.org/${encodeURI(p.doi)}`}>DOI {p.doi}</SafeLink>
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="signals-h">
        <h2 id="signals-h" className="mb-2 flex items-center gap-2 text-base font-semibold"><Users className="size-4 text-muted" aria-hidden="true" />Is this professor taking students?</h2>
        <ScanPanel professor={professor} onScanned={() => { signals.reload(); reload(); }} />
        {signals.loading ? <Loading what="Loading signals" /> : signals.error ? <ErrorBox error={signals.error} onRetry={signals.reload} /> : !signals.data?.items.length ? (
          <Empty>No signals yet. Check the lab page to look for them.</Empty>
        ) : (
          <ul className="mt-3 space-y-2">
            {signals.data.items.map((s) => (
              <li key={s.id} className="rounded-lg border border-line bg-surface p-3 shadow-xs">
                <p className="flex items-center gap-1 text-sm font-medium"><Quote className="size-3.5 text-muted" aria-hidden="true" />{label(s.kind)}</p>
                <blockquote className="my-2 border-l-4 border-gold-fill pl-3 break-words whitespace-pre-wrap">{s.text}</blockquote>
                <p className="text-xs text-muted">
                  Seen {formatDate(s.observed_at)}
                  {s.source_url && (
                    <>
                      {" - "}
                      <SafeLink href={s.source_url}>{s.source_url}</SafeLink>
                    </>
                  )}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="email-h" className="flex flex-col gap-3">
        <h2 id="email-h" className="flex items-center gap-2 text-base font-semibold"><Mail className="size-4 text-muted" aria-hidden="true" />Email</h2>
        {emails.data && emails.data.items.length > 0 && (
          <ul className="space-y-1">
            {emails.data.items.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center gap-2 text-sm">
                <Button onClick={() => { setDrafting(false); setOpenEmail(e); }}>{e.subject}</Button>
                <Badge>{label(e.status)}</Badge>
                {e.sent_at && <span className="text-muted">sent {formatDateTime(e.sent_at)}</span>}
              </li>
            ))}
          </ul>
        )}
        {openEmail ? (
          <EmailEditor key={openEmail.id} email={openEmail} professor={professor} onChanged={emails.reload} />
        ) : drafting ? (
          <Card>
            <DraftStarter professor={professor} onCreated={(d: DraftOut) => { setDrafting(false); setOpenEmail(d); emails.reload(); }} />
          </Card>
        ) : (
          <div><Button variant="primary" onClick={() => setDrafting(true)}>Write an email</Button></div>
        )}
        {openEmail && <div><Button onClick={() => { setOpenEmail(null); setDrafting(true); }}>Start another draft</Button></div>}
      </section>
    </PageShell>
  );
}

function ContactForm({ professor, onSaved }: { professor: Professor; onSaved: () => void }) {
  const [email, setEmail] = useState(professor.email ?? "");
  const [labUrl, setLabUrl] = useState(professor.lab_url ?? "");
  const [position, setPosition] = useState<string[]>(professor.position ? [professor.position] : []);
  const [accepting, setAccepting] = useState<string[]>([professor.accepting_status]);
  const [topics, setTopics] = useState<string[]>(professor.topics);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const [note, setNote] = useState("");
  const facets = useProfessorFacets();
  const vocab = useVocabData();
  const vocabOpts = useVocabOptions();

  async function save() {
    setBusy(true);
    setError(undefined);
    setNote("");
    try {
      await apiJson<Professor>(`/professors/${professor.id}`, jsonInit("PATCH", professorPatchBody({ email, labUrl, position, accepting, topics })));
      setNote("Saved.");
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? new Error(`Could not save. Check the email and URL. (${e.message})`) : new Error(String(e)));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <TextField label="Email (only if public)" type="email" value={email} onChange={setEmail} />
        <TextField label="Lab page URL" value={labUrl} onChange={setLabUrl} hint="Starts with http:// or https://" />
        <SearchSelect label="Position" options={facetOptions(facets?.positions)} value={position[0] ?? ""} onChange={(v) => setPosition(v ? [v] : [])} allowCustom placeholder="Choose or type a position" />
        <SearchSelect label="Taking students" options={enumOptions(vocabOpts?.accepting_statuses ?? Object.keys(ACCEPTING_LABEL))} value={accepting[0] ?? ""} onChange={(v) => setAccepting(v ? [v] : [])} placeholder="Choose a status" />
        <div className="sm:col-span-2">
          <MultiSelect label="Research topics" options={mergeOptions(facetOptions(facets?.topics), vocab ? topicOptions(vocab) : [])} value={topics} onChange={setTopics} allowCustom placeholder="Search or add topics..." />
        </div>
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button type="submit" disabled={busy}>Save contact details</Button>
          {professor.lab_url && <SafeLink href={professor.lab_url}>Open lab page</SafeLink>}
          <span role="status" className="text-sm text-muted">{note}</span>
        </div>
        {error && <div className="sm:col-span-2"><ErrorBox error={error} /></div>}
      </form>
    </Card>
  );
}

function ScanPanel({ professor, onScanned }: { professor: Professor; onScanned: () => void }) {
  const [url, setUrl] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const tasks = useTasks();
  const { active: job, last } = useJob("professor_signals", professor.id);
  const busy = starting || job !== undefined;
  useJobDone("professor_signals", onScanned, professor.id);

  async function scan() {
    setStarting(true);
    setError("");
    try {
      const body = url.trim() ? { url: url.trim() } : {};
      await tasks.startJob(() => apiJson<JobStarted>(`/professors/${professor.id}/scan-signals`, jsonInit("POST", body)), { kind: "professor_signals", target: professor.id });
    } catch (e) {
      setError(scanErrorMessage(e));
    } finally {
      setStarting(false);
    }
  }
  return (
    <Card className="mb-3 flex flex-col gap-3">
      <TextField label="Page to check (optional)" value={url} onChange={setUrl} placeholder={professor.lab_url ?? "https://..."} hint="Leave empty to use the saved lab page." />
      <div><Button disabled={busy} onClick={() => void scan()}>{busy ? "Checking in the background..." : "Check lab page"}</Button></div>
      {error && <InlineError>{error}</InlineError>}
      <div aria-live="polite">
        {job && <p role="status" className="text-sm text-muted">{progressLine(job) || "Reading the page..."}</p>}
        {!job && last?.status === "failed" && <InlineError>{`The scan failed${last.error ? `: ${last.error}` : "."}`}</InlineError>}
        {!job && last?.status === "done" && (
          <p role="status" className="text-sm">
            Found {resultNumber(last, "signals_added") ?? 0} new {resultNumber(last, "signals_added") === 1 ? "signal" : "signals"}.
            {typeof last.result?.accepting_status === "string" && <> Status: {label(last.result.accepting_status)}.</>}
          </p>
        )}
      </div>
    </Card>
  );
}
