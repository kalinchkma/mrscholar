import { useMemo, useState } from "react";
import { apiJson } from "../lib/api";
import { progressLine, resultNumber, type JobStarted } from "../lib/tasks";
import { useJob, useJobDone, useTasks } from "../lib/TasksProvider";
import { formatDate, formatDateTime, label } from "../lib/format";
import { jsonInit, useApiQuery } from "../lib/hooks";
import { ACCEPTING_LABEL, scanErrorMessage } from "../lib/professors";
import { contactGuidance, contactTitle, countryName, enrichErrorMessage, safeContacts, safeLinks, workHref, type ProfessorFull } from "../lib/professorDirectory";
import { enumOptions, facetOptions, mergeOptions } from "../lib/choices";
import { professorPatchBody } from "../lib/peopleOptions";
import { topicOptions } from "../lib/vocab";
import { MultiSelect } from "@/components/MultiSelect";
import { SearchSelect } from "@/components/SearchSelect";
import { useProfessorFacets, useVocabData, useVocabOptions } from "./professors/useChoices";
import { ExternalAnchor } from "./professors/ExternalAnchor";
import type { DraftOut, OutreachEmail, Page, Professor, Signal } from "../lib/types";
import { DraftStarter, EmailEditor } from "../components/EmailDraft";
import { SafeLink } from "../components/SafeLink";
import { ArrowLeft, BookOpen, Building2, Compass, Globe, KeyRound, Link2, Mail, MapPin, Quote, RefreshCw, Users } from "lucide-react";
import { Badge, Button, Card, Empty, ErrorBox, Loading, TextField } from "../components/ui";
import { InlineError, MetaItem, PageHeader, PageShell } from "./parts";

export function ProfessorDetail({ id, onBack }: { id: number; onBack: () => void }) {
  const prof = useApiQuery<ProfessorFull>(`/professors/${id}`);
  if (prof.loading) return <Loading what="Loading professor" />;
  if (prof.error || !prof.data) return <ErrorBox error={prof.error ?? new Error("Not found")} onRetry={prof.reload} />;
  return <Body professor={prof.data} reload={prof.reload} onBack={onBack} />;
}

const CONTACT_ICON: Record<string, typeof Mail> = { email: Mail, homepage: Globe, lab: Building2, orcid: Link2, openalex: Link2 };
const BTN = "inline-flex min-h-9 items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm font-medium text-fg no-underline hover:border-accent hover:bg-accent-soft";

function Body({ professor, reload, onBack }: { professor: ProfessorFull; reload: () => void; onBack: () => void }) {
  const signals = useApiQuery<Page<Signal>>(`/professors/${professor.id}/signals?limit=50`);
  const emails = useApiQuery<Page<OutreachEmail>>(`/outreach-emails?professor_id=${professor.id}&limit=50`);
  const facets = useProfessorFacets();
  const [openEmail, setOpenEmail] = useState<OutreachEmail | null>(null);
  const [drafting, setDrafting] = useState(false);
  const acc = ACCEPTING_LABEL[professor.accepting_status];
  const contacts = useMemo(() => safeContacts(professor.contact), [professor.contact]);
  const links = useMemo(() => safeLinks(professor.links), [professor.links]);
  const university = facets?.universities.find((u) => u.value === String(professor.university_id))?.label ?? null;
  const place = [university, countryName(professor.country_code)].filter(Boolean).join(", ");
  const keywords = [...new Set([...professor.keywords, ...professor.topics])];

  return (
    <PageShell>
      <div>
        <Button onClick={onBack}><ArrowLeft aria-hidden="true" />Back to professors</Button>
      </div>
      <PageHeader title={professor.name} />
      <Card className="gap-3">
        <MetaItem icon={Building2} className="text-sm">{[professor.position, professor.department, professor.lab_name].filter(Boolean).join(" - ") || "No details"}</MetaItem>
        {place && <MetaItem icon={MapPin} className="text-sm">{place}</MetaItem>}
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={acc.tone}>{acc.text}</Badge>
        </div>
        <dl aria-label="Metrics" className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
          <div className="flex gap-1"><dt className="text-muted">h-index</dt><dd className="font-medium tabular-nums">{professor.h_index ?? "-"}</dd></div>
          <div className="flex gap-1"><dt className="text-muted">Citations</dt><dd className="font-medium tabular-nums">{professor.citations != null ? professor.citations.toLocaleString() : "-"}</dd></div>
          <div className="flex gap-1"><dt className="text-muted">Works</dt><dd className="font-medium tabular-nums">{professor.works_count != null ? professor.works_count.toLocaleString() : "-"}</dd></div>
        </dl>
        {contacts.length > 0 ? (
          <ul className="flex flex-wrap gap-2" aria-label="Contact">
            {contacts.map((c) => {
              const Icon = CONTACT_ICON[c.kind] ?? Link2;
              return (
                <li key={`${c.kind}-${c.url}`}>
                  <ExternalAnchor href={c.url} className={BTN}><Icon className="size-4" aria-hidden="true" />{contactTitle(c)}</ExternalAnchor>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-sm text-muted">No contact route found yet.</p>
        )}
        <RefreshPanel professor={professor} onRefreshed={reload} />
      </Card>

      <section aria-labelledby="reach-h">
        <h2 id="reach-h" className="mb-2 flex items-center gap-2 text-base font-semibold"><Compass className="size-4 text-muted" aria-hidden="true" />How to reach</h2>
        {contacts.length === 0 ? (
          <Empty>No public contact was found. Press "Refresh details" to look again, or search the university directory for this person.</Empty>
        ) : (
          <ol className="space-y-2">
            {contacts.map((c, i) => (
              <li key={`${c.kind}-${c.url}`} className="rounded-lg border border-line bg-surface p-3 shadow-xs">
                <p className="text-sm font-medium"><span className="text-muted">{i + 1}.</span> <ExternalAnchor href={c.url}>{contactTitle(c)}</ExternalAnchor></p>
                <p className="text-sm text-muted">{contactGuidance(c.kind)}</p>
              </li>
            ))}
          </ol>
        )}
      </section>

      {links.length > 0 && (
        <section aria-labelledby="links-h">
          <h2 id="links-h" className="mb-2 flex items-center gap-2 text-base font-semibold"><Link2 className="size-4 text-muted" aria-hidden="true" />Links</h2>
          <ul className="flex flex-col gap-1 text-sm">
            {links.map((l) => <li key={l.url}><ExternalAnchor href={l.url}>{l.label || l.url}</ExternalAnchor></li>)}
          </ul>
        </section>
      )}

      <section aria-labelledby="papers-h">
        <h2 id="papers-h" className="mb-2 flex items-center gap-2 text-base font-semibold"><BookOpen className="size-4 text-muted" aria-hidden="true" />Recent publications</h2>
        {professor.recent_works.length === 0 ? (
          <Empty>No publications collected yet. Press "Refresh details" to load them.</Empty>
        ) : (
          <ul className="space-y-2">
            {professor.recent_works.map((w, i) => {
              const href = workHref(w);
              return (
                <li key={`${w.title}-${i}`} className="rounded-lg border border-line bg-surface p-3 shadow-xs">
                  <p className="font-medium break-words">{href ? <ExternalAnchor href={href}>{w.title}</ExternalAnchor> : w.title}</p>
                  <p className="text-sm text-muted">{[w.venue, w.year].filter(Boolean).join(", ")}</p>
                  {w.doi && <p className="text-sm text-muted break-all">DOI {w.doi.replace(/^https?:\/\/(dx\.)?doi\.org\//i, "")}</p>}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {keywords.length > 0 && (
        <section aria-labelledby="kw-h">
          <h2 id="kw-h" className="mb-2 flex items-center gap-2 text-base font-semibold"><KeyRound className="size-4 text-muted" aria-hidden="true" />Keywords and topics</h2>
          <ul className="flex flex-wrap gap-1.5">{keywords.map((t) => <li key={t}><Badge>{t}</Badge></li>)}</ul>
        </section>
      )}

      <section aria-labelledby="edit-h" className="flex flex-col gap-2">
        <h2 id="edit-h" className="text-base font-semibold">Your notes on contact details</h2>
        <ContactForm professor={professor} onSaved={reload} />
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

/** "Refresh details": POST /professors/{id}/enrich, follow the job, then reload the professor. */
function RefreshPanel({ professor, onRefreshed }: { professor: ProfessorFull; onRefreshed: () => void }) {
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const tasks = useTasks();
  const { active: job, last } = useJob("professor_enrich", professor.id);
  const busy = starting || job !== undefined;
  useJobDone("professor_enrich", onRefreshed, professor.id);

  async function refresh() {
    setStarting(true);
    setError("");
    try {
      await tasks.startJob(() => apiJson<JobStarted>(`/professors/${professor.id}/enrich`, jsonInit("POST", undefined)), { kind: "professor_enrich", target: professor.id });
    } catch (e) {
      setError(enrichErrorMessage(e));
    } finally {
      setStarting(false);
    }
  }
  const warnings = Array.isArray(last?.result?.warnings) ? (last.result.warnings as unknown[]).filter((w): w is string => typeof w === "string") : [];
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={busy} onClick={() => void refresh()}><RefreshCw className={busy ? "animate-spin" : undefined} aria-hidden="true" />{busy ? "Refreshing..." : "Refresh details"}</Button>
        <span className="text-xs text-muted">{professor.enriched_at ? `Last refreshed ${formatDate(professor.enriched_at)}` : "Not refreshed yet"}</span>
      </div>
      <div aria-live="polite" className="flex flex-col gap-2">
        {job && <p role="status" className="text-sm text-muted">{progressLine(job) || "Loading contact details and publications..."}</p>}
        {error && <InlineError>{error}</InlineError>}
        {!job && last?.status === "failed" && <InlineError>{`The refresh failed${last.error ? `: ${last.error}` : "."}`}</InlineError>}
        {!job && last?.status === "done" && (
          <p role="status" className="text-sm">Details refreshed.</p>
        )}
        {!job && warnings.length > 0 && (
          <ul aria-label="Refresh warnings" className="list-disc pl-5 text-sm text-warn">
            {warnings.map((w, i) => <li key={i} className="break-words">{w}</li>)}
          </ul>
        )}
      </div>
    </div>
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
