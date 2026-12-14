import { useMemo } from "react";
import { daysUntil, formatDate, label, toIsoDate } from "../lib/format";
import { useApiQuery } from "../lib/hooks";
import { sortOutreach } from "../lib/professors";
import type { OutreachEmail, Page, Professor } from "../lib/types";
import { Badge, Empty, ErrorBox, Loading } from "../components/ui";

function followUpText(e: OutreachEmail): { text: string; tone: "plain" | "warn" | "bad" } {
  if (!e.follow_up_at || (e.status !== "sent" && e.status !== "no_reply")) return { text: "", tone: "plain" };
  const date = toIsoDate(new Date(e.follow_up_at));
  const d = daysUntil(date);
  if (d < 0) return { text: `Follow-up overdue since ${formatDate(date)}`, tone: "bad" };
  if (d === 0) return { text: "Follow up today", tone: "warn" };
  return { text: `Follow up ${formatDate(date)} (in ${d} ${d === 1 ? "day" : "days"})`, tone: d <= 3 ? "warn" : "plain" };
}

export function Outreach({ onOpenProfessor }: { onOpenProfessor: (id: number) => void }) {
  const emails = useApiQuery<Page<OutreachEmail>>("/outreach-emails?limit=200");
  const profs = useApiQuery<Page<Professor>>("/professors?limit=200");
  const names = useMemo(() => new Map((profs.data?.items ?? []).map((p) => [p.id, p.name])), [profs.data]);
  const sorted = useMemo(() => sortOutreach(emails.data?.items ?? []), [emails.data]);

  if (emails.loading) return <Loading what="Loading outreach" />;
  if (emails.error) return <ErrorBox error={emails.error} onRetry={emails.reload} />;
  if (!sorted.length) return <Empty>No emails yet. Open a professor and choose "Write an email".</Empty>;
  return (
    <ul className="space-y-2" aria-label="Outreach emails">
      {sorted.map((e) => {
        const f = followUpText(e);
        return (
          <li key={e.id} className="rounded-lg border border-line bg-surface p-3">
            <button type="button" className="text-left font-semibold break-words underline-offset-2 hover:underline" onClick={() => onOpenProfessor(e.professor_id)}>
              {names.get(e.professor_id) ?? `Professor ${e.professor_id}`}
            </button>
            <p className="break-words text-sm text-muted">{e.subject}</p>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <Badge tone={e.status === "replied_positive" ? "good" : e.status === "replied_negative" ? "bad" : "plain"}>{label(e.status)}</Badge>
              {e.sent_at && <span className="text-xs text-muted">Sent {formatDate(e.sent_at)}</span>}
              {f.text && <Badge tone={f.tone}>{f.text}</Badge>}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
