import { lazy, Suspense, useState } from "react";
import { apiFetch, apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { daysUntil, formatDate, formatDateTime, label, nextDeadline } from "../lib/format";
import { buildPlan } from "../lib/plan";
import type { Application, Change, Opportunity, Page } from "../lib/types";
import { feeText } from "../components/OpportunityCard";
import { SafeLink } from "../components/SafeLink";
import { ArrowLeft, CalendarClock, CheckSquare, FileText, History, ListChecks, MapPin, Receipt, Square } from "lucide-react";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Badge, Button, Empty, ErrorBox, Loading } from "../components/ui";
import { MetaItem, SectionCard } from "./parts";
import { Card } from "../components/ui";
import { RelatedSections } from "./opportunities/RelatedSections";
import { FundingSection, HowToApplySection, MatchSection, SourceSection, TimelineSection } from "./opportunities/DetailSections";

const StageGuide = lazy(() => import("../components/StageGuide"));

export function OpportunityDetail({ id, onBack, onTracker, onOpenOpportunity }: { id: number; onBack: () => void; onTracker: () => void; onOpenOpportunity?: (id: number) => void }) {
  const opp = useApiQuery<Opportunity>(`/opportunities/${id}`);
  const changes = useApiQuery<Page<Change>>(`/opportunities/${id}/changes?limit=10`);
  const apps = useApiQuery<Page<Application>>(`/applications?opportunity_id=${id}&limit=1`);
  const [tracking, setTracking] = useState<Error | null>(null);

  async function track() {
    setTracking(null);
    try {
      await apiJson<Application>("/applications", jsonInit("POST", { opportunity_id: id, stage: "interested" }));
      apps.reload();
    } catch (e) {
      setTracking(e instanceof Error ? e : new Error(String(e)));
    }
  }
  async function untrack(appId: number) {
    const res = await apiFetch(`/applications/${appId}`, { method: "DELETE" });
    if (res.ok) apps.reload();
    else setTracking(new Error(`HTTP ${res.status}`));
  }

  if (opp.loading) return <Loading />;
  if (opp.error) return <ErrorBox error={opp.error} onRetry={opp.reload} />;
  const o = opp.data;
  if (!o) return null;
  const app = apps.data?.items[0];
  const dl = nextDeadline(o.deadlines);
  const plan = buildPlan(dl);
  const docs = app?.documents ?? [];

  return (
    <article className="mx-auto w-full max-w-6xl">
      <Button onClick={onBack}><ArrowLeft aria-hidden="true" />Back</Button>
      <header className="my-5">
        <h1 className="text-2xl font-semibold tracking-tight break-words">{o.title}</h1>
        <MetaItem icon={MapPin} className="mt-1 text-sm">{[o.university_name, o.country].filter(Boolean).join(" - ") || "Unknown institution"}</MetaItem>
        <div className="mt-3 flex flex-wrap gap-2">
          <Badge>{label(o.type)}</Badge>
          <Badge>{label(o.funding_type)}</Badge>
          <Badge tone={o.verification === "verified" ? "good" : o.verification === "stale" || o.verification === "changed" ? "warn" : "plain"}>{label(o.verification)}</Badge>
          {o.status !== "active" && <Badge tone="bad">{label(o.status)}</Badge>}
        </div>
      </header>

      <Card className="mb-6 flex-row flex-wrap items-center gap-3">
        {o.official_url ? (
          <SafeLink href={o.official_url}>Official page</SafeLink>
        ) : (
          <span className="text-muted">No official link recorded</span>
        )}
        <span className="text-sm text-muted">Last checked: {o.last_checked ? formatDateTime(o.last_checked) : "never"}</span>
        {app ? (
          <>
            <Badge tone="good">Tracked: {label(app.stage)}</Badge>
            <Button onClick={onTracker}>Open tracker</Button>
            <ConfirmDialog
              trigger={<Button variant="danger">Stop tracking</Button>}
              title="Stop tracking this application?"
              description="Its steps and notes are removed from your tracker."
              confirmLabel="Stop tracking"
              onConfirm={() => void untrack(app.id)}
            />
          </>
        ) : (
          <Button variant="primary" onClick={() => void track()} disabled={apps.loading}>Track this application</Button>
        )}
      </Card>
      {tracking && <div className="mb-4"><ErrorBox error={tracking} /></div>}

      <div className="grid gap-4 lg:grid-cols-2">
        <SectionCard title="Overview" icon={FileText}>
          {o.description && <p className="mb-2 whitespace-pre-line break-words">{o.description}</p>}
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 border-t border-line pt-3 text-sm">
            <dt className="text-muted">Funding</dt>
            <dd>{o.amount_text ?? label(o.funding_type)}</dd>
            <dt className="text-muted">Fields</dt>
            <dd>{o.fields.length ? o.fields.join(", ") : "-"}</dd>
            <dt className="text-muted">Intake</dt>
            <dd>{o.intake ?? "-"}</dd>
            <dt className="text-muted">Degree levels</dt>
            <dd>{o.degree_levels.length ? o.degree_levels.join(", ") : "-"}</dd>
          </dl>
        </SectionCard>

        <FundingSection o={o} />
        <TimelineSection o={o} />
        <HowToApplySection o={o} />
        <MatchSection o={o} />
        <SourceSection o={o} />

        <RelatedSections o={o} onOpen={onOpenOpportunity} />

        <SectionCard title="Fee and waiver" icon={Receipt}>
          <p>{feeText(o)}</p>
          <p className="text-sm text-muted">{o.fee_waiver ? (o.fee_waiver_text ?? "A fee waiver is available. Check the official page for how to ask.") : "No fee waiver recorded."}</p>
          <p className="mt-2 text-xs text-muted">Fees change. Always confirm on the official page.</p>
        </SectionCard>

        <SectionCard title="Deadlines" icon={CalendarClock}>
          {o.deadlines.length === 0 ? (
            <p className="text-muted">No deadline listed.</p>
          ) : (
            <ul className="space-y-1">
              {o.deadlines.map((d) => (
                <li key={d.id}>
                  {d.is_rolling ? "Rolling" : formatDate(d.date)}
                  {d.date && !d.is_rolling && <span className={daysUntil(d.date) < 7 ? "text-danger" : daysUntil(d.date) < 30 ? "text-warn" : "text-muted"}> ({daysUntil(d.date)} days)</span>}
                  {d.round && <span> - {d.round}</span>}
                  {d.note && <span className="text-muted"> - {d.note}</span>}
                </li>
              ))}
            </ul>
          )}
        </SectionCard>

        <SectionCard title="Step-by-step plan" icon={ListChecks}>
          {app && app.steps.length > 0 ? (
            <ol className="list-decimal space-y-1 pl-6">
              {app.steps.map((s, i) => (
                <li key={i} className={s.done ? "text-muted line-through" : ""}>
                  {s.title} {s.due && <span className="text-muted">(by {formatDate(s.due)})</span>}
                </li>
              ))}
            </ol>
          ) : plan.length === 0 ? (
            <p className="text-muted">The plan needs a dated deadline. This one has none, so follow the guide below.</p>
          ) : (
            <>
              <p className="mb-2 text-sm text-muted">Counted back from the deadline on {formatDate(dl)}.</p>
              <ol className="space-y-1">
                {plan.map((p) => (
                  <li key={p.stage}>
                    <span className="font-medium">{p.stage}. {p.title}</span>{" "}
                    <span className={p.overdue ? "text-danger" : "text-muted"}>by {formatDate(p.date)}{p.overdue ? " (date passed)" : ""}</span>
                  </li>
                ))}
              </ol>
            </>
          )}
        </SectionCard>

        <SectionCard title="Document checklist" icon={CheckSquare} className="lg:col-span-2">
          {docs.length > 0 ? (
            <ul className="space-y-1.5">
              {docs.map((d, i) => (
                <li key={i}>
                  {d.done ? <CheckSquare className="mr-1 inline size-4 text-success" role="img" aria-label="Done" /> : <Square className="mr-1 inline size-4 text-muted" role="img" aria-label="To do" />}{d.name}
                </li>
              ))}
            </ul>
          ) : (
            <Empty>Track this application to keep your own document checklist. The Guide below lists the usual documents.</Empty>
          )}
        </SectionCard>

        <SectionCard title="Recent changes" icon={History} className="lg:col-span-2">
          {changes.loading && <Loading />}
          {changes.error && <ErrorBox error={changes.error} onRetry={changes.reload} />}
          {changes.data && (changes.data.items.length === 0 ? (
            <p className="text-muted">No changes seen since we started watching this page.</p>
          ) : (
            <ul className="space-y-1 text-sm">
              {changes.data.items.map((c) => (
                <li key={c.id} className="break-words">
                  {formatDateTime(c.at)}: <strong>{label(c.field)}</strong> {c.old_value ?? "(empty)"} &rarr; {c.new_value ?? "(empty)"}
                </li>
              ))}
            </ul>
          ))}
        </SectionCard>

        <SectionCard title="Guide: stage A to K" icon={ListChecks} className="lg:col-span-2">
          <Suspense fallback={<Loading what="Loading guide" />}>
            <StageGuide />
          </Suspense>
        </SectionCard>
      </div>
    </article>
  );
}
