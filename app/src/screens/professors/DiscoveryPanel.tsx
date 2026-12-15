import { useState } from "react";
import { Globe2, Search } from "lucide-react";
import { SearchSelect } from "@/components/SearchSelect";
import { apiJson } from "../../lib/api";
import { jsonInit, useApiQuery } from "../../lib/hooks";
import { worldDiscoverBody, worldDiscoverError, type Coverage, type DiscoveryStatus } from "../../lib/professorDirectory";
import { progressLine, resultNumber, type JobStarted } from "../../lib/tasks";
import { useJob, useJobDone, useTasks } from "../../lib/TasksProvider";
import { countryOptions } from "../../lib/vocab";
import { Button, Card } from "../../components/ui";
import { InlineError } from "../parts";
import { UniversityPicker } from "./UniversityPicker";
import { useVocabData } from "./useChoices";

const stat = (n: number) => n.toLocaleString();

/** Numbers from GET /professors/discovery: how much of the world is covered so far. */
export function CoverageStrip({ coverage }: { coverage: Coverage | undefined }) {
  if (!coverage) return null;
  const items = [
    { label: "Professors", value: stat(coverage.professors) },
    { label: "Universities covered", value: `${stat(coverage.universities_with_professors)} of ${stat(coverage.universities)}` },
    { label: "With email", value: stat(coverage.with_email) },
    { label: "With website", value: stat(coverage.with_homepage) },
  ];
  return (
    <dl aria-label="Coverage" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {items.map((i) => (
        <div key={i.label} className="rounded-lg border border-line bg-surface p-3">
          <dt className="text-xs text-muted">{i.label}</dt>
          <dd className="text-lg font-semibold tabular-nums text-fg">{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Coverage strip plus the "Find professors" form (by university or by country). The job lives in the shared task list, so it survives page switches. */
export function DiscoveryPanel({ onFinished }: { onFinished: () => void }) {
  const status = useApiQuery<DiscoveryStatus>("/professors/discovery");
  const [mode, setMode] = useState<"university" | "country">("university");
  const [uni, setUni] = useState<string[]>([]);
  const [country, setCountry] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const tasks = useTasks();
  const vocab = useVocabData();
  const { active: job, last } = useJob("professors");
  const busy = starting || job !== undefined;
  useJobDone("professors", () => {
    status.reload();
    onFinished();
  });
  const body = worldDiscoverBody(mode, uni, country ? [country] : []);

  async function start() {
    if (!body) return;
    setStarting(true);
    setError("");
    try {
      await tasks.startJob(() => apiJson<JobStarted>("/professors/discovery", jsonInit("POST", body)), { kind: "professors" });
    } catch (e) {
      setError(worldDiscoverError(e));
    } finally {
      setStarting(false);
    }
  }

  const created = resultNumber(last, "created") ?? 0;
  const updated = resultNumber(last, "updated") ?? 0;
  const resultError = typeof last?.result?.error === "string" ? last.result.error : "";
  return (
    <section aria-label="Find professors" className="flex flex-col gap-3">
      <CoverageStrip coverage={status.data?.coverage} />
      <Card>
        <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); if (body && !busy) void start(); }}>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="disc-mode" className="text-sm font-medium">Look in</label>
            <select id="disc-mode" value={mode} onChange={(e) => setMode(e.target.value as "university" | "country")} className="min-h-9 rounded-md border border-border bg-bg px-2 text-sm text-fg focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none">
              <option value="university">One university</option>
              <option value="country">A whole country</option>
            </select>
          </div>
          {mode === "university" ? (
            <UniversityPicker label="University to search" value={uni} onChange={setUni} single />
          ) : (
            <SearchSelect label="Country to search" options={vocab ? countryOptions(vocab) : []} value={country} onChange={setCountry} required placeholder="Choose a country..." />
          )}
          <div className="flex items-end gap-3">
            <Button type="submit" variant="primary" disabled={!body || busy}><Search aria-hidden="true" />{busy ? "Searching..." : "Find professors"}</Button>
          </div>
          <div aria-live="polite" className="flex flex-col gap-2 sm:col-span-3">
            {job && (
              <p role="status" className="flex items-center gap-2 text-sm text-muted">
                <Globe2 className="size-4 animate-pulse" aria-hidden="true" />
                {job.label}{progressLine(job) ? `: ${progressLine(job)}` : "..."} You can switch pages while this runs.
              </p>
            )}
            {error && <InlineError>{error}</InlineError>}
            {!job && last?.status === "failed" && <InlineError>{`The search failed${last.error ? `: ${last.error}` : "."}`}</InlineError>}
            {!job && last?.status === "done" && (
              <p role="status" className="text-sm text-fg">Search finished: {created} new, {updated} updated.{resultError ? ` Some data could not be loaded: ${resultError}` : ""}</p>
            )}
          </div>
        </form>
      </Card>
    </section>
  );
}
