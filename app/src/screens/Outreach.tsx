import { useMemo, useState } from "react";
import { daysUntil, formatDate, label, toIsoDate } from "../lib/format";
import { useApiQuery } from "../lib/hooks";
import { sortOutreach } from "../lib/professors";
import type { OutreachEmail, Page, Professor } from "../lib/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { MultiSelect } from "@/components/MultiSelect";
import { enumOptions } from "../lib/choices";
import { OUTREACH_STATUSES } from "../lib/professors";
import { useVocabOptions } from "./professors/useChoices";
import { Badge, Card, Empty, ErrorBox, Loading } from "../components/ui";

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
  const [statuses, setStatuses] = useState<string[]>([]);
  const vocabOpts = useVocabOptions();
  const all = useMemo(() => sortOutreach(emails.data?.items ?? []), [emails.data]);
  const sorted = useMemo(() => (statuses.length ? all.filter((e) => statuses.includes(e.status)) : all), [all, statuses]);

  if (emails.loading) return <Loading what="Loading outreach" />;
  if (emails.error) return <ErrorBox error={emails.error} onRetry={emails.reload} />;
  if (!all.length) return <Empty>No emails yet. Open a professor and choose "Write an email".</Empty>;
  return (
    <div className="flex flex-col gap-3">
    <div className="max-w-sm"><MultiSelect label="Status" options={enumOptions(vocabOpts?.outreach_statuses ?? OUTREACH_STATUSES)} value={statuses} onChange={setStatuses} placeholder="Any status" /></div>
    {!sorted.length ? <Empty>No emails with this status.</Empty> : (
    <Card className="p-0">
      <Table aria-label="Outreach emails">
        <TableHeader>
          <TableRow>
            <TableHead>Professor</TableHead>
            <TableHead>Subject</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Sent</TableHead>
            <TableHead>Follow-up</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {sorted.map((e) => {
            const f = followUpText(e);
            return (
              <TableRow key={e.id}>
                <TableCell className="font-medium whitespace-normal">
                  <button type="button" className="text-left break-words underline-offset-2 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none" onClick={() => onOpenProfessor(e.professor_id)}>
                    {names.get(e.professor_id) ?? `Professor ${e.professor_id}`}
                  </button>
                </TableCell>
                <TableCell className="break-words whitespace-normal text-muted">{e.subject}</TableCell>
                <TableCell><Badge tone={e.status === "replied_positive" ? "good" : e.status === "replied_negative" ? "bad" : "plain"}>{label(e.status)}</Badge></TableCell>
                <TableCell className="text-muted">{e.sent_at ? formatDate(e.sent_at) : "-"}</TableCell>
                <TableCell>{f.text ? <Badge tone={f.tone}>{f.text}</Badge> : <span className="text-muted">-</span>}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </Card>
    )}
    </div>
  );
}
