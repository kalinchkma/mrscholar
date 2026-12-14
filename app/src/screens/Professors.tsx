import { useEffect, useState } from "react";
import { apiJson } from "../lib/api";
import { progressLine, resultNumber, type JobStarted } from "../lib/tasks";
import { useJob, useJobDone, useTasks } from "../lib/TasksProvider";
import { jsonInit, useApiQuery } from "../lib/hooks";
import { loadActiveInterest } from "../lib/onboarding";
import { ACCEPTING_LABEL, discoverErrorMessage, dueCount } from "../lib/professors";
import { enumOptions, facetOptions, mergeOptions } from "../lib/choices";
import { cleanCountries, discoverBody, EMPTY_PROFESSOR_FILTERS, professorQuery, type ProfessorFilters } from "../lib/peopleOptions";
import { countryOptions, topicOptions } from "../lib/vocab";
import { MultiSelect } from "@/components/MultiSelect";
import { UniversityPicker } from "./professors/UniversityPicker";
import { useProfessorFacets, useVocabData, useVocabOptions } from "./professors/useChoices";
import type { OutreachEmail, Page, Professor } from "../lib/types";
import { Info } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge, Button, Card, Empty, ErrorBox, Loading, TextField } from "../components/ui";
import { InlineError, Note, PageHeader, PageShell } from "./parts";
import { Outreach } from "./Outreach";
import { ProfessorDetail } from "./ProfessorDetail";

type View = "directory" | "outreach";

export function Professors() {
  const [view, setView] = useState<View>("directory");
  const [openId, setOpenId] = useState<number | null>(null);
  const emails = useApiQuery<Page<OutreachEmail>>("/outreach-emails?limit=200");
  const due = dueCount(emails.data?.items ?? []);

  if (openId !== null) return <ProfessorDetail key={openId} id={openId} onBack={() => setOpenId(null)} />;
  return (
    <PageShell>
      <PageHeader eyebrow="Professors and outreach" title="Professors" subtitle="Find supervisors, check whether they take students and keep your emails to them in one place." />
      <Note icon={Info}>
        Write to one professor at a time, in your own words, and send it yourself from your own mail app. Mass emails get ignored and can get your address marked as spam, so MrScholar has no bulk sending.
        {due > 0 && <strong className="block pt-1 text-warn">{due} {due === 1 ? "follow-up is" : "follow-ups are"} due. See Outreach.</strong>}
      </Note>
      <Tabs value={view} onValueChange={(v) => setView(v as View)}>
        <TabsList aria-label="Professors views">
          <TabsTrigger value="directory">Directory</TabsTrigger>
          <TabsTrigger value="outreach">Outreach{due > 0 ? ` (${due} due)` : ""}</TabsTrigger>
        </TabsList>
        <TabsContent value="directory" className="mt-2"><Directory onOpen={setOpenId} /></TabsContent>
        <TabsContent value="outreach" className="mt-2"><Outreach onOpenProfessor={setOpenId} /></TabsContent>
      </Tabs>
    </PageShell>
  );
}

function Directory({ onOpen }: { onOpen: (id: number) => void }) {
  const [uniIds, setUniIds] = useState<string[]>([]);
  const [topics, setTopics] = useState<string[]>([]);
  const [filters, setFilters] = useState<ProfessorFilters>(EMPTY_PROFESSOR_FILTERS);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const tasks = useTasks();
  const { active: job, last } = useJob("professors");
  const busy = starting || job !== undefined;
  const facets = useProfessorFacets();
  const vocab = useVocabData();
  const vocabOpts = useVocabOptions();
  const setF = <K extends keyof ProfessorFilters>(k: K, v: ProfessorFilters[K]) => setFilters((f) => ({ ...f, [k]: v }));

  useEffect(() => {
    let cancelled = false;
    loadActiveInterest()
      .then((i) => !cancelled && i && setTopics((cur) => (cur.length ? cur : i.topics)))
      .catch(() => undefined); // topics stay empty; the user can pick them
    return () => {
      cancelled = true;
    };
  }, []);

  const list = useApiQuery<Page<Professor>>(`/professors${professorQuery(filters)}`);
  const topicChoices = mergeOptions(facetOptions(facets?.topics), vocab ? topicOptions(vocab) : []);
  const discoverIn = discoverBody(uniIds, topics);
  useJobDone("professors", () => list.reload());
  async function discover() {
    if (!discoverIn) return;
    setStarting(true);
    setError("");
    try {
      await tasks.startJob(() => apiJson<JobStarted>("/professors/discover", jsonInit("POST", discoverIn)), { kind: "professors" });
    } catch (e) {
      setError(discoverErrorMessage(e));
    } finally {
      setStarting(false);
    }
  }
  const created = resultNumber(last, "created") ?? 0;
  const updated = resultNumber(last, "updated") ?? 0;
  const found = Array.isArray(last?.result?.professor_ids) ? last.result.professor_ids.length : created + updated;

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form role="search" aria-label="Find professors" className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (discoverIn && !busy) void discover(); }}>
          <UniversityPicker label="University" value={uniIds} onChange={setUniIds} single />
          <MultiSelect label="Research topics" options={topicChoices} value={topics} onChange={setTopics} allowCustom placeholder="Search or add topics..." />
          <div className="flex items-center gap-3 sm:col-span-2">
            <Button type="submit" variant="primary" disabled={!discoverIn || busy}>{busy ? "Searching in the background..." : "Find professors"}</Button>
            {job && <span role="status" className="text-sm text-muted">{job.label}{progressLine(job) ? `: ${progressLine(job)}` : "..."} You can switch pages while this runs.</span>}
          </div>
          {error && <div className="sm:col-span-2"><InlineError>{error}</InlineError></div>}
          {!job && last?.status === "failed" && <div className="sm:col-span-2"><InlineError>{`The search failed${last.error ? `: ${last.error}` : "."}`}</InlineError></div>}
          {!job && last?.status === "done" && <p role="status" className="text-sm sm:col-span-2">Found {found} professors: {created} new, {updated} updated.</p>}
        </form>
      </Card>

      <Card>
        <form aria-label="Filter professors" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" onSubmit={(e) => e.preventDefault()}>
          <MultiSelect label="Country" options={mergeOptions(vocab ? countryOptions(vocab) : [], facetOptions(facets?.countries))} value={filters.countries} onChange={(v) => setF("countries", cleanCountries(v))} placeholder="Any country" />
          <UniversityPicker label="University filter" value={filters.universityIds} onChange={(v) => setF("universityIds", v)} extra={facetOptions(facets?.universities)} />
          <MultiSelect label="Topic" options={topicChoices} value={filters.topics} onChange={(v) => setF("topics", v)} allowCustom placeholder="Any topic" />
          <MultiSelect label="Taking students" options={enumOptions(vocabOpts?.accepting_statuses ?? Object.keys(ACCEPTING_LABEL))} value={filters.accepting} onChange={(v) => setF("accepting", v)} placeholder="Any status" />
          <MultiSelect label="Position" options={facetOptions(facets?.positions)} value={filters.positions} onChange={(v) => setF("positions", v)} allowCustom placeholder="Any position" />
          <TextField label="Filter the list by name" value={filters.q} onChange={(v) => setF("q", v)} />
        </form>
      </Card>

      {list.loading ? <Loading what="Loading professors" /> : list.error ? <ErrorBox error={list.error} onRetry={list.reload} /> : !list.data?.items.length ? (
        <Empty>No professors yet. Choose a university and press "Find professors".</Empty>
      ) : (
        <Card className="p-0">
          <Table aria-label="Professors">
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Position and department</TableHead>
                <TableHead>Taking students</TableHead>
                <TableHead className="text-right">Citations</TableHead>
                <TableHead className="text-right">h-index</TableHead>
                <TableHead>Topics</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {list.data.items.map((p) => {
                const acc = ACCEPTING_LABEL[p.accepting_status];
                return (
                  <TableRow key={p.id}>
                    <TableCell className="font-medium whitespace-normal">
                      <button type="button" className="text-left break-words underline-offset-2 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none" onClick={() => onOpen(p.id)}>{p.name}</button>
                    </TableCell>
                    <TableCell className="break-words whitespace-normal text-muted">{[p.position, p.department].filter(Boolean).join(" - ") || "No department listed"}</TableCell>
                    <TableCell><Badge tone={acc.tone}>{acc.text}</Badge></TableCell>
                    <TableCell className="text-right tabular-nums">{p.citations != null ? p.citations.toLocaleString() : <span className="text-muted">unknown</span>}</TableCell>
                    <TableCell className="text-right tabular-nums">{p.h_index != null ? p.h_index : <span className="text-muted">-</span>}</TableCell>
                    <TableCell className="max-w-64 break-words whitespace-normal text-xs text-muted">{p.topics.slice(0, 6).join(", ")}</TableCell>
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
