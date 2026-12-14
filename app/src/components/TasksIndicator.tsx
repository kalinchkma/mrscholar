import { useEffect, useState } from "react";
import { CheckCircle2, ListTodo, Loader2, XCircle } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";
import { formatElapsed, isActive, jobPercent, progressLine, recentJobs, statusText, type Job } from "../lib/tasks";
import { useTasks } from "../lib/TasksProvider";

function JobRow({ job, now }: { job: Job; now: number }) {
  const active = isActive(job);
  const failed = job.status === "failed";
  const pct = jobPercent(job);
  const line = progressLine(job);
  return (
    <li className="flex gap-2 py-2">
      <span className="mt-0.5 shrink-0" aria-hidden="true">
        {active ? <Loader2 className="size-4 animate-spin text-muted" /> : failed ? <XCircle className="size-4 text-danger" /> : <CheckCircle2 className="size-4 text-success" />}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium break-words">{job.label}</p>
        <p className="text-xs text-muted">
          {statusText(job.status)} · {formatElapsed(job.started_at, job.finished_at, now)}
        </p>
        {active && pct != null && <Progress value={pct} aria-label={`${job.label} progress`} className="mt-1 h-1.5" />}
        {active && line && <p aria-live="polite" className="mt-1 text-xs break-words text-fg">{line}</p>}
        {failed && job.error && <p role="alert" className="mt-1 text-xs break-words text-danger">{job.error}</p>}
      </div>
    </li>
  );
}

/** The popover body: running tasks, then recent ones. Pure, so it can be tested without a popover. */
export function TasksList({ jobs, now }: { jobs: Job[]; now: number }) {
  const running = jobs.filter(isActive);
  const recent = recentJobs(jobs);
  if (!running.length && !recent.length) return <p className="text-sm text-muted">No background tasks yet. Scans you start will show up here.</p>;
  return (
    <div className="flex flex-col gap-3">
      {running.length > 0 && (
        <section aria-label="Running tasks">
          <h3 className="font-mono text-xs tracking-[0.08em] text-muted uppercase">Running</h3>
          <ul className="divide-y divide-line">{running.map((j) => <JobRow key={j.id} job={j} now={now} />)}</ul>
        </section>
      )}
      {recent.length > 0 && (
        <section aria-label="Recent tasks">
          <h3 className="font-mono text-xs tracking-[0.08em] text-muted uppercase">Recent</h3>
          <ul className="divide-y divide-line">{recent.map((j) => <JobRow key={j.id} job={j} now={now} />)}</ul>
        </section>
      )}
    </div>
  );
}

/** Button with a spinner and count while jobs run; opens the task list. */
export function TasksIndicator({ className }: { className?: string }) {
  const { jobs, activeJobs } = useTasks();
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const count = activeJobs.length;

  useEffect(() => {
    if (!open && count === 0) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [open, count]);

  const label = count > 0 ? `Background tasks: ${count} running` : "Background tasks: none running";
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) setNow(Date.now()); }}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={label}
          title={label}
          className={cn("inline-flex h-9 items-center gap-1.5 rounded-lg px-2 text-sm text-muted transition-colors hover:bg-surface-2 hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", count > 0 && "text-fg", className)}
        >
          {count > 0 ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <ListTodo className="size-4" aria-hidden="true" />}
          {count > 0 && <span className="tabular-nums">{count}</span>}
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" aria-label="Background tasks" className="max-h-96 w-80 overflow-y-auto border-line bg-surface text-fg">
        <TasksList jobs={jobs} now={now} />
      </PopoverContent>
    </Popover>
  );
}
