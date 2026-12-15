import { Check, ChevronRight, Coins, MapPin, Sparkles } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge as ShBadge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { label, nextDeadline } from "../../lib/format";
import type { Opportunity } from "../../lib/types";
import { feeText } from "../../components/OpportunityCard";
import { Badge, Card } from "../../components/ui";
import { DeadlineBadge, MetaItem } from "../parts";

export type OppLayout = "list" | "grid";

/** Opportunity result: select box, title and institution, funding, deadline urgency, match score, tracked badge. */
export function OppCard({
  o,
  onOpen,
  selected,
  onToggle,
  tracked,
  layout,
  selectable = true,
}: {
  o: Opportunity;
  onOpen: (id: number) => void;
  selected: boolean;
  onToggle: (id: number, on: boolean) => void;
  tracked: boolean;
  layout: OppLayout;
  selectable?: boolean;
}) {
  const dl = nextDeadline(o.deadlines);
  const rolling = o.deadlines.some((d) => d.is_rolling);
  const place = [o.university_name, o.country].filter(Boolean).join(" - ") || "Unknown institution";
  const score = o.match ? Math.round(o.match.score) : null;
  return (
    <li className="list-none">
      <Card className={cn("h-full transition-colors hover:border-accent", selected && "border-accent bg-accent-soft")}>
        <div className="flex items-start gap-3">
          {selectable && (
            <Checkbox
              aria-label={`Select ${o.title}`}
              className="mt-1 border-border"
              checked={selected}
              onCheckedChange={(v) => onToggle(o.id, v === true)}
            />
          )}
          <div className="min-w-0 flex-1">
            <button
              type="button"
              onClick={() => onOpen(o.id)}
              className="group flex w-full items-start justify-between gap-2 rounded-sm text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <span className="min-w-0">
                <span className="block text-base font-semibold break-words group-hover:underline">{o.title}</span>
                <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                  <MetaItem icon={MapPin}>{place}</MetaItem>
                  <MetaItem icon={Coins}>{o.amount_text ?? label(o.funding_type)}</MetaItem>
                </span>
              </span>
              <ChevronRight className="mt-1 size-4 shrink-0 text-muted" aria-hidden="true" />
            </button>
            <div className={cn("mt-3 flex flex-wrap items-center gap-2", layout === "list" && "sm:mt-2")}>
              <Badge>{label(o.type)}</Badge>
              <Badge>{label(o.funding_type)}</Badge>
              <Badge tone={o.app_fee_amount === 0 || o.fee_waiver ? "good" : "plain"}>{feeText(o)}</Badge>
              <DeadlineBadge deadline={dl} rolling={rolling} />
              {score !== null && (
                <ShBadge variant={score >= 70 ? "success" : "secondary"} className={score >= 70 ? undefined : "border-line text-muted"}>
                  <Sparkles />Match {score}%
                </ShBadge>
              )}
              {o.verification === "stale" && <Badge tone="warn">Needs re-check</Badge>}
              {tracked && <ShBadge variant="goldSoft"><Check />Tracked</ShBadge>}
            </div>
          </div>
        </div>
      </Card>
    </li>
  );
}
