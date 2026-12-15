import { ArrowLeft, CalendarPlus, ExternalLink, MapPin } from "lucide-react";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { DownloadButton } from "../../components/DownloadButton";
import { SafeLink } from "../../components/SafeLink";
import { Badge, Button, Card } from "../../components/ui";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { formatDateTime, label } from "../../lib/format";
import type { Application, Opportunity, OpportunityMatch } from "../../lib/types";
import { deadlineInfo, flagEmoji } from "./facts";

const LINK_BUTTON =
  "inline-flex min-h-9 items-center gap-1.5 rounded-md bg-primary px-3 text-sm font-medium text-primary-foreground no-underline outline-none hover:opacity-90 focus-visible:ring-[3px] focus-visible:ring-ring/50";

/** Circular match score. The tooltip (and the accessible name) carry the reasons. */
export function MatchRing({ match }: { match: OpportunityMatch }) {
  const score = Math.max(0, Math.min(100, Math.round(match.score)));
  const r = 26;
  const c = 2 * Math.PI * r;
  const tone = score >= 70 ? "text-success" : score >= 40 ? "text-warn" : "text-muted";
  const reasons = match.reasons.map((x) => `${x.label}: ${x.ok === true ? "met" : x.ok === false ? "not met" : "unknown"}`).join("; ");
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            aria-label={`Match score ${score} out of 100${reasons ? `. ${reasons}` : ""}`}
            className={`relative inline-flex size-16 shrink-0 items-center justify-center rounded-full outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 ${tone}`}
          >
            <svg viewBox="0 0 64 64" className="absolute inset-0 -rotate-90" aria-hidden="true">
              <circle cx="32" cy="32" r={r} fill="none" strokeWidth="5" className="stroke-line" />
              <circle cx="32" cy="32" r={r} fill="none" strokeWidth="5" strokeLinecap="round" className="stroke-current" strokeDasharray={c} strokeDashoffset={c * (1 - score / 100)} />
            </svg>
            <span className="text-base font-semibold text-fg" aria-hidden="true">{score}</span>
          </button>
        </TooltipTrigger>
        <TooltipContent side="bottom" className="max-w-64">
          <p className="font-medium">Match {score} / 100</p>
          {match.reasons.length > 0 && (
            <ul className="mt-1 space-y-0.5">
              {match.reasons.map((x, i) => <li key={i}>{x.ok === true ? "Yes" : x.ok === false ? "No" : "?"} - {x.label}</li>)}
            </ul>
          )}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

export function Hero({ o, app, trackLoading, onBack, onTracker, onTrack, onUntrack }: {
  o: Opportunity;
  app: Application | undefined;
  trackLoading: boolean;
  onBack: () => void;
  onTracker: () => void;
  onTrack: () => void;
  onUntrack: (appId: number) => void;
}) {
  const dl = deadlineInfo(o);
  const flag = flagEmoji(o.country);
  const place = [o.university_name, o.country].filter(Boolean).join(" - ") || "Institution not stated";
  return (
    <header className="mb-5 flex flex-col gap-4">
      <div>
        <Button onClick={onBack}><ArrowLeft aria-hidden="true" />Back</Button>
      </div>
      <Card className="gap-4 bg-surface">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <Badge tone="gold">{label(o.type)}</Badge>
              {dl.phase === "open" && <Badge tone="good">Open</Badge>}
              {dl.phase === "soon" && <Badge tone="warn">Closing soon</Badge>}
              {dl.phase === "closed" && o.status === "active" && <Badge tone="bad">Closed</Badge>}
              {o.status !== "active" && <Badge tone="bad">{label(o.status)}</Badge>}
              {dl.rolling && <Badge>Rolling</Badge>}
              {o.funding_type === "full" && <Badge tone="good">Fully funded</Badge>}
              <Badge tone={o.verification === "verified" ? "good" : o.verification === "stale" || o.verification === "changed" ? "warn" : "plain"}>{label(o.verification)}</Badge>
            </div>
            <h1 className="text-2xl font-semibold tracking-tight break-words">{o.title}</h1>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 text-sm text-muted">
              <MapPin className="size-4 shrink-0" aria-hidden="true" />
              {flag && <span aria-hidden="true">{flag}</span>}
              <span className="break-words">{place}</span>
            </p>
          </div>
          {o.match && <MatchRing match={o.match} />}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {o.official_url ? (
            <SafeLink href={o.official_url} className={LINK_BUTTON}>
              <ExternalLink className="size-4" aria-hidden="true" />Official page
            </SafeLink>
          ) : (
            <span className="text-sm text-muted">No official link recorded</span>
          )}
          {app ? (
            <>
              <Badge tone="good">Tracked: {label(app.stage)}</Badge>
              <Button onClick={onTracker}>Open tracker</Button>
              <ConfirmDialog
                trigger={<Button variant="danger">Stop tracking</Button>}
                title="Stop tracking this application?"
                description="Its steps and notes are removed from your tracker."
                confirmLabel="Stop tracking"
                onConfirm={() => onUntrack(app.id)}
              />
              {dl.date && (
                <DownloadButton path="/export/deadlines.ics?scope=tracked" fallbackName="deadlines.ics">
                  <CalendarPlus className="size-4" aria-hidden="true" />Add to calendar
                </DownloadButton>
              )}
            </>
          ) : (
            <Button variant="primary" onClick={onTrack} disabled={trackLoading}>Track this application</Button>
          )}
        </div>
        <p className="text-xs text-muted">Last checked: {o.last_checked ? formatDateTime(o.last_checked) : "never"}</p>
      </Card>
    </header>
  );
}
