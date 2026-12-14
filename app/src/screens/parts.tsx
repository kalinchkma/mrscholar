import type { ReactNode } from "react";
import { useId } from "react";
import type { LucideIcon } from "lucide-react";
import { AlertCircle, CalendarClock, ChevronRight, Coins, MapPin } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge as ShBadge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { daysUntil, formatDate, label, nextDeadline } from "../lib/format";
import type { Opportunity } from "../lib/types";
import { feeText } from "../components/OpportunityCard";
import { Badge, Card } from "../components/ui";

/** Consistent page header: title, optional subtitle, actions at the right. */
export function PageHeader({ title, subtitle, actions, eyebrow }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; eyebrow?: string }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        {eyebrow && (
          <p className="mb-1.5 font-mono text-xs font-medium tracking-[0.08em] text-muted uppercase">{`// ${eyebrow}`}</p>
        )}
        <h1 className="text-2xl font-bold break-words">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** Page wrapper with the shared padding-free max width. */
export function PageShell({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("mx-auto flex w-full max-w-6xl flex-col gap-4", className)}>{children}</div>;
}

/** Inline error message (role=alert comes from Alert). */
export function InlineError({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <Alert variant="destructive" className={className}>
      <AlertCircle />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

/** Informational note card. */
export function Note({ children, icon: Icon }: { children: ReactNode; icon?: LucideIcon }) {
  return (
    <Alert role="note" className="border-line bg-surface-2">
      {Icon && <Icon />}
      <AlertDescription className="text-fg">{children}</AlertDescription>
    </Alert>
  );
}

export function StatusLine({ ok, children }: { ok: boolean; children: ReactNode }) {
  if (!ok) return <InlineError>{children}</InlineError>;
  return <p role="status" className="text-sm text-success">{children}</p>;
}

export function TextAreaField({
  label: text,
  value,
  onChange,
  rows = 4,
  hint,
  placeholder,
  mono,
  id,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  rows?: number;
  hint?: string;
  placeholder?: string;
  mono?: boolean;
  id?: string;
}) {
  const auto = useId();
  const tid = id ?? auto;
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={tid}>{text}</Label>
      <Textarea
        id={tid}
        rows={rows}
        className={cn("border-border", mono && "font-mono")}
        value={value}
        placeholder={placeholder}
        aria-describedby={hint ? `${tid}-h` : undefined}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint && <span id={`${tid}-h`} className="text-xs text-muted">{hint}</span>}
    </div>
  );
}

export function MetaItem({ icon: Icon, children, className }: { icon: LucideIcon; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs text-muted", className)}>
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="break-words">{children}</span>
    </span>
  );
}

/** Urgency by days left: danger under 7, warning under 30, otherwise muted. */
export function urgency(days: number): "danger" | "warning" | "plain" {
  if (days < 7) return "danger";
  if (days < 30) return "warning";
  return "plain";
}

export function DeadlineBadge({ deadline, rolling }: { deadline: string | null; rolling?: boolean }) {
  if (!deadline) return <Badge>{rolling ? "Rolling deadline" : "No deadline listed"}</Badge>;
  const left = daysUntil(deadline);
  if (left < 0) return <ShBadge variant="danger"><CalendarClock />Closed {formatDate(deadline)}</ShBadge>;
  const u = urgency(left);
  return (
    <ShBadge variant={u === "plain" ? "secondary" : u} className={u === "plain" ? "border-line text-muted" : undefined}>
      <CalendarClock />
      Deadline {formatDate(deadline)} ({left} d)
    </ShBadge>
  );
}

/** Opportunity list card: title, meta row with icons, semantic badges. */
export function OppListCard({ o, onOpen }: { o: Opportunity; onOpen: (id: number) => void }) {
  const dl = nextDeadline(o.deadlines);
  const rolling = o.deadlines.some((d) => d.is_rolling);
  const place = [o.university_name, o.country].filter(Boolean).join(" - ") || "Unknown institution";
  return (
    <li className="list-none">
      <Card className="h-full transition-colors hover:border-accent">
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
        <div className="mt-3 flex flex-wrap gap-2">
          <Badge>{label(o.type)}</Badge>
          <Badge>{label(o.funding_type)}</Badge>
          <Badge tone={o.app_fee_amount === 0 || o.fee_waiver ? "good" : "plain"}>{feeText(o)}</Badge>
          <DeadlineBadge deadline={dl} rolling={rolling} />
          {o.verification === "stale" && <Badge tone="warn">Needs re-check</Badge>}
        </div>
      </Card>
    </li>
  );
}

/** Card with an icon + heading, used for detail-page sections. */
export function SectionCard({ title, icon: Icon, children, className }: { title: string; icon?: LucideIcon; children: ReactNode; className?: string }) {
  return (
    <Card className={cn("flex flex-col gap-3", className)}>
      <h2 className="flex items-center gap-2 text-base font-semibold">
        {Icon && <Icon className="size-4 text-muted" aria-hidden="true" />}
        {title}
      </h2>
      <div>{children}</div>
    </Card>
  );
}
