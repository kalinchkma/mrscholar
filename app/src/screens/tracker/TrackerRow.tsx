import { useState } from "react";
import { ChevronDown, ChevronRight, ListChecks, NotebookText } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { apiJson } from "../../lib/api";
import { jsonInit } from "../../lib/hooks";
import { label, nextDeadline } from "../../lib/format";
import { nextStep } from "../../lib/tracking";
import { STAGES, type Application, type ApplicationStage, type Opportunity } from "../../lib/types";
import { Card } from "../../components/ui";
import { DeadlineBadge, MetaItem } from "../parts";
import { AppDetails, type AppPatch } from "./AppDetails";

/** One tracked application: select box, title, deadline urgency, next step, notes, stage; expands to steps and notes. */
export function TrackerRow({
  app,
  opp,
  selected,
  onToggle,
  onOpen,
  onChanged,
  onError,
}: {
  app: Application;
  opp: Opportunity | undefined;
  selected: boolean;
  onToggle: (id: number, on: boolean) => void;
  onOpen: (opportunityId: number) => void;
  onChanged: () => void;
  onError: (e: Error) => void;
}) {
  const [open, setOpen] = useState(false);
  const title = opp?.title ?? `Opportunity #${app.opportunity_id}`;
  const dl = opp ? nextDeadline(opp.deadlines) : null;
  const rolling = !!opp?.deadlines.some((d) => d.is_rolling);
  const next = nextStep(app);
  const done = app.steps.filter((s) => s.done).length;

  async function patch(body: AppPatch) {
    try {
      await apiJson<Application>(`/applications/${app.id}`, jsonInit("PATCH", body));
      onChanged();
    } catch (e) {
      onError(e instanceof Error ? e : new Error(String(e)));
    }
  }

  return (
    <li className="list-none">
      <Card className={cn("flex flex-col gap-3", selected && "border-accent bg-accent-soft")}>
        <div className="flex items-start gap-3">
          <Checkbox aria-label={`Select ${title}`} className="mt-1 border-border" checked={selected} onCheckedChange={(v) => onToggle(app.id, v === true)} />
          <div className="min-w-0 flex-1">
            <button type="button" className="text-left font-semibold break-words underline-offset-2 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none" onClick={() => onOpen(app.opportunity_id)}>
              {title}
            </button>
            {opp && (opp.university_name || opp.country) && (
              <p className="text-xs text-muted">{[opp.university_name, opp.country].filter(Boolean).join(" - ")}</p>
            )}
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5">
              {opp ? <DeadlineBadge deadline={dl} rolling={rolling} /> : null}
              {next ? (
                <MetaItem icon={ChevronRight}>Next: {next.title}{next.due ? ` (${next.due})` : ""}</MetaItem>
              ) : (
                app.steps.length > 0 && <MetaItem icon={ListChecks}>All steps done</MetaItem>
              )}
              {app.steps.length > 0 && <MetaItem icon={ListChecks}>{done} of {app.steps.length} steps</MetaItem>}
            </div>
            {app.notes && (
              <p className="mt-2 flex items-start gap-1 text-xs text-muted">
                <NotebookText className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                <span className="line-clamp-2 break-words">{app.notes}</span>
              </p>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Select value={app.stage} onValueChange={(v) => void patch({ stage: v as ApplicationStage })}>
              <SelectTrigger aria-label={`Stage for ${title}`} className="min-h-8 w-36 border-border">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {STAGES.map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}
              </SelectContent>
            </Select>
            <button
              type="button"
              aria-expanded={open}
              aria-label={`${open ? "Hide" : "Show"} steps and notes for ${title}`}
              onClick={() => setOpen((v) => !v)}
              className="rounded-md p-1.5 text-muted outline-none hover:bg-surface-2 hover:text-fg focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} aria-hidden="true" />
            </button>
          </div>
        </div>
        {open && <AppDetails app={app} patch={patch} />}
      </Card>
    </li>
  );
}
