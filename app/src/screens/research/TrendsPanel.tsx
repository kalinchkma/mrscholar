import { useState } from "react";
import { useJob, useJobDone, useTasks } from "../../lib/TasksProvider";
import { progressLine, type JobStarted } from "../../lib/tasks";
import { apiJson } from "../../lib/api";
import { jsonInit, useApiQuery } from "../../lib/hooks";
import { researchErrorMessage } from "../../lib/research";
import { trendBars, trendRefreshMessage } from "../../lib/researchExtras";
import type { Trend, TrendRefreshOut } from "../../lib/types-research";
import { TrendingUp } from "lucide-react";
import { Button, Card, Empty, ErrorBox, Loading } from "../../components/ui";
import { InlineError } from "../parts";
import { MultiSelect } from "@/components/MultiSelect";
import { buildQuery } from "../../lib/choices";
import { cleanFieldIds, fieldIdOptions } from "../../lib/peopleOptions";
import { useVocabData } from "../professors/useChoices";

export function TrendsPanel() {
  const vocab = useVocabData();
  const [fieldIds, setFieldIds] = useState<string[]>([]);
  const trends = useApiQuery<Trend[]>(`/trends${buildQuery({ limit: 30, field_ids: cleanFieldIds(fieldIds) })}`);
  const tasks = useTasks();
  const { active: job, last } = useJob("trends");
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState("");
  const running = starting || job !== undefined;
  useJobDone("trends", () => trends.reload());

  async function refresh() {
    setStarting(true);
    setStartError("");
    try {
      await tasks.startJob(() => apiJson<JobStarted>("/trends/refresh", jsonInit("POST", { field_ids: cleanFieldIds(fieldIds, 10) })), { kind: "trends" });
    } catch (e) {
      setStartError(researchErrorMessage(e));
    } finally {
      setStarting(false);
    }
  }
  const msg = startError
    ? { ok: false, text: startError }
    : job
      ? null
      : last?.status === "failed"
        ? { ok: false, text: `Refresh failed${last.error ? `: ${last.error}` : "."}` }
        : last?.status === "done" && last.result
          ? { ok: (last.result.status as string) !== "error", text: trendRefreshMessage(last.result as unknown as TrendRefreshOut) }
          : null;
  const bars = trendBars(trends.data ?? [], 12);

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold"><TrendingUp className="size-4 text-muted" aria-hidden="true" />Growing topics in your fields</h2>
            <p className="text-sm text-muted">Year-over-year growth in published works, from OpenAlex topic counts.</p>
          </div>
          <Button variant="primary" disabled={running} aria-busy={running} onClick={() => void refresh()}>{running ? "Refreshing in the background..." : "Refresh trends"}</Button>
        </div>
        <div className="mt-3 max-w-md">
          <MultiSelect label="Fields" options={fieldIdOptions(vocab)} value={fieldIds} onChange={setFieldIds} max={10} placeholder="Your interest fields" />
        </div>
        <div aria-live="polite">
          {job && progressLine(job) && <p role="status" className="mt-2 text-sm text-muted">{progressLine(job)}</p>}
          {msg && (msg.ok ? <p role="status" className="mt-2 text-sm text-success">{msg.text}</p> : <InlineError className="mt-2">{msg.text}</InlineError>)}
        </div>
      </Card>
      {trends.loading ? <Loading what="Loading trends" /> : trends.error ? <ErrorBox error={trends.error} onRetry={trends.reload} /> : bars.length === 0 ? (
        <Empty>No trends yet. They fill in automatically from the fields in your interest profile, or press Refresh trends to fetch them now.</Empty>
      ) : (
        <ol aria-label="Growing topics" className="grid gap-2">
          {bars.map((b) => (
            <li key={b.key} className="rounded-lg border border-line bg-surface p-3 shadow-xs">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-medium break-words">{b.name}</span>
                <span className="text-sm text-gold">{b.label}</span>
              </div>
              <svg role="img" aria-label={`${b.name}: growth ${b.label}`} viewBox="0 0 100 4" preserveAspectRatio="none" className="mt-2 h-2 w-full">
                <rect x="0" y="0" width="100" height="4" rx="2" className="fill-surface-2" />
                {b.pct > 0 && <rect x="0" y="0" width={b.pct} height="4" rx="2" className="fill-gold-fill" />}
              </svg>
              <p className="mt-1 text-xs text-muted">{b.works.toLocaleString()} works in {b.year}</p>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
