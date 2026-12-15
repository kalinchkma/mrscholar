import { lazy, Suspense } from "react";
import { CalendarClock, Check, CheckSquare, CircleHelp, FileText, History, ListChecks, Receipt, ShieldCheck, Square, X } from "lucide-react";
import { feeText } from "../../components/OpportunityCard";
import { SafeLink } from "../../components/SafeLink";
import { Empty, ErrorBox, Loading } from "../../components/ui";
import { daysUntil, formatDate, formatDateTime, label } from "../../lib/format";
import { buildPlan } from "../../lib/plan";
import type { Query } from "../../lib/hooks";
import type { Application, Change, Opportunity, Page } from "../../lib/types";
import { fitFor, SOON_DAYS } from "./facts";
import { NotStated, Section } from "./Section";

const StageGuide = lazy(() => import("../../components/StageGuide"));

function text(v: unknown): string | null {
  if (v === null || v === undefined || v === "") return null;
  if (Array.isArray(v)) {
    const parts = v.map(text).filter((x): x is string => !!x);
    return parts.length ? parts.join(", ") : null;
  }
  if (typeof v === "object") return null;
  return String(v);
}

function OfficialHint({ o, children }: { o: Opportunity; children: string }) {
  return (
    <NotStated>
      {children}
      {(o.apply_url || o.official_url) && <> <SafeLink href={o.apply_url || o.official_url}>Official page</SafeLink></>}
    </NotStated>
  );
}

export function Overview({ o }: { o: Opportunity }) {
  const rows: [string, string][] = [];
  if (o.fields.length) rows.push(["Fields", o.fields.join(", ")]);
  if (o.intake) rows.push(["Intake", o.intake]);
  if (o.degree_levels.length) rows.push(["Degree levels", o.degree_levels.join(", ")]);
  if (!o.description && !rows.length) return null;
  return (
    <Section title="Overview" icon={FileText}>
      {o.description && <p className="leading-relaxed whitespace-pre-line break-words">{o.description}</p>}
      {rows.length > 0 && (
        <dl className={`grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 ${o.description ? "mt-3 border-t border-line pt-3" : ""}`}>
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted">{k}</dt>
              <dd className="break-words">{v}</dd>
            </div>
          ))}
        </dl>
      )}
    </Section>
  );
}

interface Req { key: string; name: string; value: string }

export function requirements(o: Opportunity): Req[] {
  const el = o.eligibility ?? {};
  const names: [string, string][] = [
    ["nationalities", "Nationalities"], ["min_gpa", "Minimum GPA"], ["degree_required", "Degree required"],
    ["age_limit", "Age limit"], ["work_experience", "Work experience"], ["notes", "Notes"],
  ];
  const out: Req[] = [];
  for (const [key, name] of names) {
    const v = text(el[key]);
    if (v) out.push({ key, name, value: v });
  }
  for (const [test, score] of Object.entries(o.english_tests ?? {})) {
    const v = text(score);
    if (v) out.push({ key: `english:${test}`, name: test, value: `${v} minimum` });
  }
  return out;
}

function FitIcon({ ok }: { ok: boolean | null | undefined }) {
  if (ok === true) return <Check className="mt-0.5 size-4 shrink-0 text-success" role="img" aria-label="Met" />;
  if (ok === false) return <X className="mt-0.5 size-4 shrink-0 text-danger" role="img" aria-label="Not met" />;
  if (ok === null) return <CircleHelp className="mt-0.5 size-4 shrink-0 text-muted" role="img" aria-label="Unknown" />;
  return <span className="mt-2 ml-1.5 mr-1.5 size-1 shrink-0 rounded-full bg-muted" aria-hidden="true" />;
}

export function Eligibility({ o }: { o: Opportunity }) {
  const reqs = requirements(o);
  const reasons = o.match?.reasons;
  return (
    <Section title="Eligibility" icon={ShieldCheck}>
      {reqs.length === 0 ? (
        <OfficialHint o={o}>Eligibility is not stated. Check the</OfficialHint>
      ) : (
        <ul className="space-y-2">
          {reqs.map((r) => (
            <li key={r.key} className="flex items-start gap-2">
              <FitIcon ok={r.key === "notes" ? undefined : fitFor(r.key, reasons)} />
              <span className="break-words"><span className="text-muted">{r.name}: </span>{r.value}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

export function HowToApply({ o }: { o: Opportunity }) {
  const docs = (o.documents ?? []).map(text).filter((x): x is string => !!x);
  const url = o.apply_url || o.official_url;
  const steps = (o.how_to_apply ?? "").split("\n").map((s) => s.trim()).filter(Boolean);
  return (
    <Section title="How to apply" icon={ListChecks}>
      <div className="space-y-3">
        {steps.length > 1 ? (
          <ol className="space-y-2">
            {steps.map((s, i) => (
              <li key={i} className="flex gap-3">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold" aria-hidden="true">{i + 1}</span>
                <span className="min-w-0 break-words">{s}</span>
              </li>
            ))}
          </ol>
        ) : steps.length === 1 ? (
          <p className="break-words">{steps[0]}</p>
        ) : null}
        {docs.length > 0 && (
          <ul className="list-disc space-y-1 pl-6" aria-label="Documents required">
            {docs.map((d, i) => <li key={i} className="break-words">{d}</li>)}
          </ul>
        )}
        {steps.length === 0 && docs.length === 0 && (
          url ? <OfficialHint o={o}>Application steps are not listed here. Follow the instructions on the</OfficialHint>
            : <NotStated>Application steps are not listed here.</NotStated>
        )}
        {url && steps.length + docs.length > 0 && <p><SafeLink href={url}>Apply</SafeLink></p>}
      </div>
    </Section>
  );
}

export function Timeline({ o }: { o: Opportunity }) {
  const items = [...o.deadlines].sort((a, b) => (a.date ?? "9999").localeCompare(b.date ?? "9999"));
  return (
    <Section title="Deadlines & timeline" icon={CalendarClock}>
      {items.length === 0 ? (
        <OfficialHint o={o}>No deadline listed. Check the</OfficialHint>
      ) : (
        <ol className="ml-2 border-l border-line">
          {items.map((d) => {
            const left = d.date && !d.is_rolling ? daysUntil(d.date) : null;
            const soon = left !== null && left >= 0 && left < SOON_DAYS;
            return (
              <li key={d.id} className="relative pb-4 pl-5 last:pb-0">
                <span className={`absolute top-1.5 -left-[5px] size-2.5 rounded-full border-2 border-surface ${soon ? "bg-warn" : left !== null && left < 0 ? "bg-muted" : "bg-accent"}`} aria-hidden="true" />
                <p className="font-medium">
                  {d.is_rolling ? "Rolling" : formatDate(d.date)}
                  {left !== null && <span className={`ml-2 text-xs ${soon ? "font-medium text-warn" : "text-muted"}`}>({left < 0 ? "passed" : `${left} days`})</span>}
                </p>
                {(d.round || d.note) && (
                  <p className="text-muted break-words">{[d.round, d.note].filter(Boolean).join(" - ")}</p>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </Section>
  );
}

export function FeeCard({ o }: { o: Opportunity }) {
  const known = o.app_fee_amount != null || o.fee_waiver;
  return (
    <Section title="Fee and waiver" icon={Receipt}>
      {known ? (
        <>
          <p>{feeText(o)}</p>
          <p className="text-muted">{o.fee_waiver ? (o.fee_waiver_text ?? "A fee waiver is available. Check the official page for how to ask.") : "No fee waiver recorded."}</p>
        </>
      ) : (
        <NotStated>Fee not stated. Check the official page.</NotStated>
      )}
      <p className="mt-2 text-xs text-muted">Fees change. Always confirm on the official page.</p>
    </Section>
  );
}

export function StepPlan({ o, app }: { o: Opportunity; app: Application | undefined }) {
  const dl = o.deadlines.map((d) => d.date).filter((d): d is string => !!d).sort();
  const next = dl.find((d) => daysUntil(d) >= 0) ?? dl[dl.length - 1] ?? null;
  const plan = buildPlan(next);
  return (
    <Section title="Step-by-step plan" icon={ListChecks}>
      {app && app.steps.length > 0 ? (
        <ol className="list-decimal space-y-1 pl-6">
          {app.steps.map((s, i) => (
            <li key={i} className={s.done ? "text-muted line-through" : ""}>
              {s.title} {s.due && <span className="text-muted">(by {formatDate(s.due)})</span>}
            </li>
          ))}
        </ol>
      ) : plan.length === 0 ? (
        <NotStated>The plan needs a dated deadline. This one has none, so follow the guide below.</NotStated>
      ) : (
        <>
          <p className="mb-2 text-muted">Counted back from the deadline on {formatDate(next)}.</p>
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
    </Section>
  );
}

export function DocChecklist({ app }: { app: Application | undefined }) {
  const docs = app?.documents ?? [];
  return (
    <Section title="Document checklist" icon={CheckSquare}>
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
    </Section>
  );
}

export function RecentChanges({ changes }: { changes: Query<Page<Change>> }) {
  return (
    <Section title="Recent changes" icon={History}>
      {changes.loading && <Loading />}
      {changes.error && <ErrorBox error={changes.error} onRetry={changes.reload} />}
      {changes.data && (changes.data.items.length === 0 ? (
        <NotStated>No changes seen since we started watching this page.</NotStated>
      ) : (
        <ul className="space-y-1">
          {changes.data.items.map((c) => (
            <li key={c.id} className="break-words">
              {formatDateTime(c.at)}: <strong>{label(c.field)}</strong> {c.old_value ?? "(empty)"} &rarr; {c.new_value ?? "(empty)"}
            </li>
          ))}
        </ul>
      ))}
    </Section>
  );
}

export function GuideSection() {
  return (
    <Section title="Guide: stage A to K" icon={ListChecks}>
      <Suspense fallback={<Loading what="Loading guide" />}>
        <StageGuide />
      </Suspense>
    </Section>
  );
}
