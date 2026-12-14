import { useEffect, useState } from "react";
import { apiJson } from "../lib/api";
import { splitList } from "../lib/format";
import { jsonInit, useApiQuery } from "../lib/hooks";
import { loadActiveInterest } from "../lib/onboarding";
import { ACCEPTING_LABEL, discoverErrorMessage, dueCount } from "../lib/professors";
import type { DiscoverIn, DiscoverOut, OutreachEmail, Page, Professor, UniversityFull } from "../lib/types";
import { Info } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge, Button, Card, Empty, ErrorBox, Loading, SelectField, TextField } from "../components/ui";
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
      <PageHeader title="Professors" subtitle="Find supervisors, check whether they take students and keep your emails to them in one place." />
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
  const [uniQuery, setUniQuery] = useState("");
  const [uniSearch, setUniSearch] = useState("");
  const [uniId, setUniId] = useState("");
  const [topics, setTopics] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<DiscoverOut>();

  useEffect(() => {
    const t = setTimeout(() => setUniSearch(uniQuery.trim()), 250);
    return () => clearTimeout(t);
  }, [uniQuery]);

  useEffect(() => {
    let cancelled = false;
    loadActiveInterest()
      .then((i) => !cancelled && i && setTopics((cur) => cur || i.topics.join(", ")))
      .catch(() => undefined); // topics stay empty; the user can type them
    return () => {
      cancelled = true;
    };
  }, []);

  const unis = useApiQuery<Page<UniversityFull>>(`/universities?limit=30&q=${encodeURIComponent(uniSearch)}`);
  const params = new URLSearchParams({ limit: "50" });
  if (uniId) params.set("university_id", uniId);
  if (q.trim()) params.set("q", q.trim());
  const list = useApiQuery<Page<Professor>>(`/professors?${params.toString()}`);

  const topicList = splitList(topics);
  async function discover() {
    setBusy(true);
    setError("");
    setResult(undefined);
    try {
      const body: DiscoverIn = { university_id: Number(uniId), topics: topicList };
      setResult(await apiJson<DiscoverOut>("/professors/discover", jsonInit("POST", body)));
      list.reload();
    } catch (e) {
      setError(discoverErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form role="search" aria-label="Find professors" className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (uniId && topicList.length && !busy) void discover(); }}>
          <TextField label="Search universities" value={uniQuery} onChange={setUniQuery} placeholder="Name of a university" />
          <SelectField
            label="University"
            value={uniId}
            onChange={setUniId}
            any="Choose a university"
            options={(unis.data?.items ?? []).map((u) => ({ value: String(u.id), label: u.country ? `${u.name} (${u.country})` : u.name }))}
          />
          <div className="sm:col-span-2">
            <TextField label="Research topics" value={topics} onChange={setTopics} hint="Separate topics with commas. Filled from your interests." />
          </div>
          <div className="flex items-center gap-3 sm:col-span-2">
            <Button type="submit" variant="primary" disabled={!uniId || !topicList.length || busy}>{busy ? "Searching, this can take a minute..." : "Find professors"}</Button>
            {busy && <span role="status" className="text-sm text-muted">Asking OpenAlex for authors and papers...</span>}
          </div>
          {error && <div className="sm:col-span-2"><InlineError>{error}</InlineError></div>}
          {result && <p role="status" className="text-sm sm:col-span-2">Found {result.professor_ids.length} professors: {result.created} new, {result.updated} updated.</p>}
        </form>
      </Card>

      <TextField label="Filter the list by name" value={q} onChange={setQ} />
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
