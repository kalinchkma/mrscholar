import { lazy, Suspense, useState } from "react";
import { apiFetch, apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { daysUntil, formatDate, formatDateTime, label, nextDeadline } from "../lib/format";
import { buildPlan } from "../lib/plan";
import type { Application, Change, Opportunity, Page } from "../lib/types";
import { feeText } from "../components/OpportunityCard";
import { SafeLink } from "../components/SafeLink";
import { Badge, Button, Card, Empty, ErrorBox, Loading } from "../components/ui";

const StageGuide = lazy(() => import("../components/StageGuide"));

export function OpportunityDetail({ id, onBack, onTracker }: { id: number; onBack: () => void; onTracker: () => void }) {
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
    <article>
      <Button onClick={onBack}>&larr; Back</Button>
      <header className="my-4">
        <h1 className="text-2xl font-semibold break-words">{o.title}</h1>
        <p className="text-muted break-words">{[o.university_name, o.country].filter(Boolean).join(" - ")}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          <Badge>{label(o.type)}</Badge>
          <Badge>{label(o.funding_type)}</Badge>
          <Badge tone={o.verification === "verified" ? "good" : o.verification === "stale" || o.verification === "changed" ? "warn" : "plain"}>{label(o.verification)}</Badge>
          {o.status !== "active" && <Badge tone="bad">{label(o.status)}</Badge>}
        </div>
      </header>

      <div className="mb-6 flex flex-wrap items-center gap-3">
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
            <Button variant="danger" onClick={() => void untrack(app.id)}>Stop tracking</Button>
          </>
        ) : (
          <Button variant="primary" onClick={() => void track()} disabled={apps.loading}>Track this application</Button>
        )}
      </div>
      {tracking && <ErrorBox error={tracking} />}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-2 text-lg font-semibold">Overview</h2>
          {o.description && <p className="mb-2 whitespace-pre-line break-words">{o.description}</p>}
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-muted">Funding</dt>
            <dd>{o.amount_text ?? label(o.funding_type)}</dd>
            <dt className="text-muted">Fields</dt>
            <dd>{o.fields.length ? o.fields.join(", ") : "-"}</dd>
            <dt className="text-muted">Intake</dt>
            <dd>{o.intake ?? "-"}</dd>
            <dt className="text-muted">Degree levels</dt>
            <dd>{o.degree_levels.length ? o.degree_levels.join(", ") : "-"}</dd>
          </dl>
        </Card>

        <Card>
          <h2 className="mb-2 text-lg font-semibold">Fee and waiver</h2>
          <p>{feeText(o)}</p>
          <p className="text-sm text-muted">{o.fee_waiver ? (o.fee_waiver_text ?? "A fee waiver is available. Check the official page for how to ask.") : "No fee waiver recorded."}</p>
          <p className="mt-2 text-xs text-muted">Fees change. Always confirm on the official page.</p>
        </Card>

        <Card>
          <h2 className="mb-2 text-lg font-semibold">Deadlines</h2>
          {o.deadlines.length === 0 ? (
            <p className="text-muted">No deadline listed.</p>
          ) : (
            <ul className="space-y-1">
              {o.deadlines.map((d) => (
                <li key={d.id}>
                  {d.is_rolling ? "Rolling" : formatDate(d.date)}
                  {d.date && !d.is_rolling && <span className="text-muted"> ({daysUntil(d.date)} days)</span>}
                  {d.round && <span> - {d.round}</span>}
                  {d.note && <span className="text-muted"> - {d.note}</span>}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <h2 className="mb-2 text-lg font-semibold">Step-by-step plan</h2>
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
        </Card>

        <Card className="lg:col-span-2">
          <h2 className="mb-2 text-lg font-semibold">Document checklist</h2>
          {docs.length > 0 ? (
            <ul className="space-y-1">
              {docs.map((d, i) => (
                <li key={i}>
                  <span role="img" aria-label={d.done ? "Done" : "To do"}>{d.done ? "☑" : "☐"}</span> {d.name}
                </li>
              ))}
            </ul>
          ) : (
            <Empty>Track this application to keep your own document checklist. The Guide below lists the usual documents.</Empty>
          )}
        </Card>

        <Card className="lg:col-span-2">
          <h2 className="mb-2 text-lg font-semibold">Recent changes</h2>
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
        </Card>

        <Card className="lg:col-span-2">
          <h2 className="mb-2 text-lg font-semibold">Guide: stage A to K</h2>
          <Suspense fallback={<Loading what="Loading guide" />}>
            <StageGuide />
          </Suspense>
        </Card>
      </div>
    </article>
  );
}
