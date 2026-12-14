import { daysUntil, formatDate, label, nextDeadline } from "../lib/format";
import type { Opportunity } from "../lib/types";
import { Badge } from "./ui";

export function feeText(o: Opportunity): string {
  if (o.app_fee_amount === 0) return "No application fee";
  if (o.fee_waiver) return "Fee waiver available";
  if (o.app_fee_amount != null) return `Fee ${o.app_fee_amount} ${o.app_fee_currency ?? ""}`.trim();
  return "Fee unknown";
}

export function OpportunityCard({ o, onOpen }: { o: Opportunity; onOpen: (id: number) => void }) {
  const dl = nextDeadline(o.deadlines);
  const left = dl ? daysUntil(dl) : null;
  const rolling = o.deadlines.some((d) => d.is_rolling);
  return (
    <li className="rounded-lg border border-line bg-surface p-3">
      <button type="button" onClick={() => onOpen(o.id)} className="block w-full text-left">
        <span className="block text-base font-semibold break-words">{o.title}</span>
        <span className="block text-sm text-muted break-words">
          {[o.university_name, o.country].filter(Boolean).join(" - ") || "Unknown institution"}
        </span>
      </button>
      <div className="mt-2 flex flex-wrap gap-2">
        <Badge>{label(o.type)}</Badge>
        <Badge>{label(o.funding_type)}</Badge>
        <Badge tone={o.app_fee_amount === 0 || o.fee_waiver ? "good" : "plain"}>{feeText(o)}</Badge>
        {dl ? (
          <Badge tone={left !== null && left < 0 ? "bad" : left !== null && left <= 14 ? "warn" : "plain"}>
            {left !== null && left < 0 ? `Closed ${formatDate(dl)}` : `Deadline ${formatDate(dl)}${left !== null ? ` (${left} d)` : ""}`}
          </Badge>
        ) : rolling ? (
          <Badge>Rolling deadline</Badge>
        ) : (
          <Badge>No deadline listed</Badge>
        )}
        {o.match && <Badge tone={o.match.score >= 70 ? "good" : "plain"}>Match {Math.round(o.match.score)}%</Badge>}
        {o.amount_value != null && <Badge>{`${o.amount_value.toLocaleString()} ${o.amount_currency ?? ""}`.trim()}</Badge>}
        {o.verification === "stale" && <Badge tone="warn">Needs re-check</Badge>}
      </div>
    </li>
  );
}
