import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, GraduationCap, Loader2, Rss, TrendingUp, type LucideIcon } from "lucide-react";
import { Badge as ShBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AUTOMATION_KINDS,
  KIND_LABELS,
  errorMessage,
  failedSourcesNote,
  fetchStatus,
  pollInterval,
  relativeTime,
  runBootstrap,
  statusLabel,
  statusTone,
  type AutomationKind,
  type AutomationStatus,
  type StatusTone,
} from "../../lib/automation";
import { progressPercent, progressText, scheduleNote } from "../../lib/discovery";
import { Progress } from "@/components/ui/progress";
import { progressLine } from "../../lib/tasks";
import { useJob, useJobDone, useTasks } from "../../lib/TasksProvider";

const ICONS: Record<AutomationKind, LucideIcon> = { feeds: Rss, universities: GraduationCap, professors: BookOpen, trends: TrendingUp };
const TONE_VARIANT = { plain: "secondary", good: "success", warn: "warning", bad: "danger", gold: "goldSoft" } as const satisfies Record<StatusTone, string>;

const TILES: { key: keyof AutomationStatus["counts"]; label: string }[] = [
  { key: "opportunities", label: "Opportunities" },
  { key: "sources_auto", label: "Auto sources" },
  { key: "professors", label: "Professors" },
  { key: "trend_topics", label: "Trend topics" },
];

/** Polls /automation/status: every 5 s while something runs, otherwise every 60 s. */
function useAutomationStatus() {
  const [status, setStatus] = useState<AutomationStatus>();
  const [error, setError] = useState<Error>();
  const [nonce, setNonce] = useState(0);
  const latest = useRef<AutomationStatus | undefined>(undefined);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const s = await fetchStatus();
        if (cancelled) return;
        latest.current = s;
        setStatus(s);
        setError(undefined);
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e : new Error(String(e)));
      }
      if (!cancelled) timer = setTimeout(() => void tick(), pollInterval(latest.current));
    };
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [nonce]);

  const refresh = useCallback(() => setNonce((n) => n + 1), []);
  return { status, error, refresh };
}

export function AutomationCard({ onOpenSources }: { onOpenSources?: () => void } = {}) {
  const { status, error, refresh } = useAutomationStatus();
  const [starting, setStarting] = useState(false);
  const [note, setNote] = useState("");
  const [failure, setFailure] = useState("");

  const tasks = useTasks();
  const { active: bootJob, last: bootLast } = useJob("bootstrap");
  const running = starting || bootJob !== undefined || (status?.running.length ?? 0) > 0;
  useJobDone("bootstrap", refresh);
  useJobDone("discovery", refresh);
  useJobDone("collect", refresh);

  async function runNow() {
    setStarting(true);
    setFailure("");
    setNote("");
    try {
      const r = await runBootstrap();
      setNote(r.started.length ? "Started. Results appear here as they arrive." : "Everything is already running or up to date.");
      refresh();
      await tasks.refresh();
    } catch (e) {
      setFailure(e instanceof Error ? e.message : "The run could not be started.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <Card className="mb-8 gap-4 border-line py-4" aria-label="Automation">
      <CardHeader className="px-4">
        <CardTitle className="text-lg">Automation</CardTitle>
        <CardDescription className="text-muted">MrScholar keeps collecting in the background. Nothing here needs your attention unless it says so.</CardDescription>
        <CardAction>
          <Button onClick={() => void runNow()} disabled={running} aria-busy={running}>
            {running && <Loader2 className="animate-spin" aria-hidden="true" />}
            {running ? "Running..." : "Run now"}
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-4 px-4">
        <div aria-live="polite">
          {bootJob && progressLine(bootJob) && <p role="status" className="text-sm">{progressLine(bootJob)}</p>}
          {!bootJob && bootLast?.status === "failed" && <p role="alert" className="text-sm text-danger">Setup failed{bootLast.error ? `: ${bootLast.error}` : "."}</p>}
          {note && <p role="status" className="text-sm">{note}</p>}
          {failure && <p role="alert" className="text-sm text-danger">{failure}</p>}
        </div>
        {error && !status && (
          <p role="alert" className="text-sm text-danger">
            Could not load the automation status. <Button variant="outline" size="sm" onClick={refresh}>Try again</Button>
          </p>
        )}
        {!status && !error && (
          <div role="status" className="space-y-2">
            <span className="sr-only">Loading automation status</span>
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        )}
        {status && (
          <>
            <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4" aria-label="Totals">
              {TILES.map((t) => (
                <li key={t.key} className="rounded-lg border border-line bg-surface-2 p-3">
                  <p className="text-2xl font-semibold tabular-nums">{status.counts[t.key]}</p>
                  <p className="text-xs text-muted">{t.label}</p>
                </li>
              ))}
            </ul>
            <ul className="divide-y divide-line rounded-lg border border-line" aria-label="Automation status">
              {AUTOMATION_KINDS.map((k) => {
                const ks = status.kinds[k];
                const Icon = ICONS[k];
                const state = status.running.includes(k) ? "running" : ks.status;
                const problem = state === "running" ? null : (failedSourcesNote(ks.sources) ?? errorMessage(ks.error_type));
                return (
                  <li key={k} className="flex flex-wrap items-center gap-x-3 gap-y-1 p-3">
                    <Icon className="size-5 shrink-0 text-muted" aria-hidden="true" />
                    <div className="min-w-0 flex-1 basis-48">
                      <p className="font-medium">{KIND_LABELS[k].title}</p>
                      <p className="text-xs text-muted">{KIND_LABELS[k].hint}</p>
                      {problem && <p className="mt-1 text-sm text-fg">{problem}</p>}
                      {k === "universities" && status.discovery && (
                        <div className="mt-2 space-y-1">
                          <Progress value={progressPercent(status.discovery.universities_checked, status.discovery.universities_total)} aria-label="University pages progress" />
                          <p className="text-xs text-fg">{progressText(status.discovery)}</p>
                          <p className="text-xs text-muted">{scheduleNote(status.discovery)} (<button type="button" onClick={onOpenSources} className="rounded-sm text-accent underline underline-offset-2 hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">change on the Sources screen</button>)</p>
                        </div>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-sm text-muted">
                      <ShBadge variant={TONE_VARIANT[statusTone(state)]}>{statusLabel(state)}</ShBadge>
                      <span>Last run: {relativeTime(ks.last_finished ?? ks.last_started)}</span>
                      {ks.found != null && <span>Found {ks.found}</span>}
                      {ks.added != null && <span>Added {ks.added}</span>}
                    </div>
                  </li>
                );
              })}
            </ul>
            {error && <p role="alert" className="text-xs text-danger">Could not refresh just now. Showing the last known status.</p>}
          </>
        )}
      </CardContent>
    </Card>
  );
}
