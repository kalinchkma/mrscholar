import { Check, CircleHelp, X } from "lucide-react";
import type { ReactNode } from "react";
import { SafeLink } from "../../components/SafeLink";
import { daysUntil, formatDate, formatDateTime, label, nextDeadline } from "../../lib/format";
import type { Opportunity } from "../../lib/types";
import { SectionCard } from "../parts";

function text(v: unknown): string | null {
  if (v === null || v === undefined || v === "") return null;
  if (Array.isArray(v)) {
    const parts = v.map(text).filter((x): x is string => !!x);
    return parts.length ? parts.join(", ") : null;
  }
  if (typeof v === "object") return null;
  return String(v);
}

type Row = [string, string];

function Rows({ rows }: { rows: Row[] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function fundingRows(o: Opportunity): Row[] {
  const rows: Row[] = [];
  const amount = o.amount_value != null ? `${o.amount_value.toLocaleString()} ${o.amount_currency ?? ""}`.trim() : o.amount_text;
  if (amount) rows.push(["Amount", amount]);
  if (o.funding_type && o.funding_type !== ("unknown" as never)) rows.push(["Funding type", label(o.funding_type)]);
  const el = o.eligibility ?? {};
  const names: [string, string][] = [
    ["nationalities", "Nationalities"], ["min_gpa", "Minimum GPA"], ["degree_required", "Degree required"],
    ["age_limit", "Age limit"], ["work_experience", "Work experience"], ["notes", "Notes"],
  ];
  for (const [key, name] of names) {
    const v = text(el[key]);
    if (v) rows.push([name, v]);
  }
  for (const [test, score] of Object.entries(o.english_tests ?? {})) {
    const v = text(score);
    if (v) rows.push([test, `${v} minimum`]);
  }
  return rows;
}

export function FundingSection({ o }: { o: Opportunity }) {
  const rows = fundingRows(o);
  if (!rows.length) return null;
  return <SectionCard title="Funding & eligibility"><Rows rows={rows} /></SectionCard>;
}

export function TimelineSection({ o }: { o: Opportunity }) {
  const dl = nextDeadline(o.deadlines);
  const rows: Row[] = [];
  if (dl) {
    const d = daysUntil(dl);
    rows.push(["Deadline", `${formatDate(dl)} (${d < 0 ? "passed" : `${d} days left`})`]);
  }
  if (o.intake) rows.push(["Intake", o.intake]);
  if (o.duration) rows.push(["Duration", o.duration]);
  if (!rows.length) return null;
  return <SectionCard title="Deadline & timeline"><Rows rows={rows} /></SectionCard>;
}

export function HowToApplySection({ o }: { o: Opportunity }) {
  const docs = (o.documents ?? []).map(text).filter((x): x is string => !!x);
  const url = o.apply_url || o.official_url;
  if (!o.how_to_apply && !docs.length && !url) return null;
  return (
    <SectionCard title="How to apply">
      <div className="space-y-3">
        {o.how_to_apply && <p className="whitespace-pre-line break-words">{o.how_to_apply}</p>}
        {docs.length > 0 && (
          <ul className="list-disc space-y-1 pl-6" aria-label="Documents required">
            {docs.map((d, i) => <li key={i} className="break-words">{d}</li>)}
          </ul>
        )}
        {url && <p><SafeLink href={url}>Apply</SafeLink></p>}
      </div>
    </SectionCard>
  );
}

export function MatchSection({ o }: { o: Opportunity }) {
  const m = o.match;
  if (!m) return null;
  const icon = (ok: boolean | null): ReactNode =>
    ok === true ? <Check className="size-4 text-success" role="img" aria-label="Met" />
      : ok === false ? <X className="size-4 text-danger" role="img" aria-label="Not met" />
        : <CircleHelp className="size-4 text-muted" role="img" aria-label="Unknown" />;
  return (
    <SectionCard title="Match">
      <p className="mb-2 text-lg font-semibold">{Math.round(m.score)} / 100</p>
      <ul className="space-y-1 text-sm">
        {m.reasons.map((r, i) => <li key={i} className="flex items-center gap-2">{icon(r.ok)}<span className="break-words">{r.label}</span></li>)}
      </ul>
    </SectionCard>
  );
}

export function SourceSection({ o }: { o: Opportunity }) {
  const srcs = o.sources ?? [];
  if (!srcs.length) return null;
  return (
    <SectionCard title="Source">
      <ul className="space-y-1 text-sm">
        {srcs.map((s) => (
          <li key={s.id} className="break-words">
            {s.name}
            {s.last_checked && <span className="text-muted"> - last checked {formatDateTime(s.last_checked)}</span>}
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}
