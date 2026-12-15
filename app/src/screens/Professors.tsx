import { useEffect, useMemo, useState } from "react";
import { Info, Users } from "lucide-react";
import { useApiQuery } from "../lib/hooks";
import { dueCount } from "../lib/professors";
import { EMPTY_DIRECTORY_FILTERS, hasActiveFilters, SORT_OPTIONS, type DirectoryFilters, type SortKey } from "../lib/professorDirectory";
import type { OutreachEmail, Page } from "../lib/types";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button, Empty, ErrorBox } from "../components/ui";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Note, PageHeader, PageShell } from "./parts";
import { Outreach } from "./Outreach";
import { ProfessorDetail } from "./ProfessorDetail";
import { DiscoveryPanel } from "./professors/DiscoveryPanel";
import { ProfessorCard } from "./professors/ProfessorCard";
import { ProfessorFilters } from "./professors/ProfessorFilters";
import { ResultsSkeleton } from "./professors/ResultsSkeleton";
import { useProfessorFacets } from "./professors/useChoices";
import { usePagedProfessors } from "./professors/usePagedProfessors";

type View = "directory" | "outreach";

const SEARCH_DEBOUNCE_MS = 300;

export function Professors() {
  const [view, setView] = useState<View>("directory");
  const [openId, setOpenId] = useState<number | null>(null);
  const emails = useApiQuery<Page<OutreachEmail>>("/outreach-emails?limit=200");
  const due = dueCount(emails.data?.items ?? []);

  if (openId !== null) return <ProfessorDetail key={openId} id={openId} onBack={() => setOpenId(null)} />;
  return (
    <PageShell>
      <PageHeader eyebrow="Professors and outreach" title="Professors" subtitle="Find supervisors anywhere in the world, see how to reach them and keep your emails to them in one place." />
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
  const [filters, setFilters] = useState<DirectoryFilters>(EMPTY_DIRECTORY_FILTERS);
  const [search, setSearch] = useState("");
  const facets = useProfessorFacets();

  // The search box is debounced: the list is only requested once typing pauses.
  useEffect(() => {
    const t = setTimeout(() => setFilters((f) => (f.q === search ? f : { ...f, q: search })), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [search]);

  const list = usePagedProfessors(filters);
  const setF = <K extends keyof DirectoryFilters>(k: K, v: DirectoryFilters[K]) => setFilters((f) => ({ ...f, [k]: v }));
  const universities = useMemo(() => new Map((facets?.universities ?? []).map((u) => [u.value, u.label ?? u.value])), [facets]);
  const filtered = hasActiveFilters(filters);
  const clear = () => {
    setSearch("");
    setFilters((f) => ({ ...EMPTY_DIRECTORY_FILTERS, sort: f.sort }));
  };

  return (
    <div className="flex flex-col gap-4">
      <DiscoveryPanel onFinished={list.reload} />

      <div className="flex flex-wrap items-end gap-3">
        <div className="flex min-w-48 flex-1 flex-col gap-1.5">
          <Label htmlFor="prof-search">Search professors</Label>
          <Input id="prof-search" type="search" className="min-h-9 border-border" placeholder="Name, topic or university" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="prof-sort">Sort by</Label>
          <select id="prof-sort" value={filters.sort} onChange={(e) => setF("sort", e.target.value as SortKey)} className="min-h-9 rounded-md border border-border bg-bg px-2 text-sm text-fg focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none">
            {SORT_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
      </div>
      <ProfessorFilters filters={filters} set={setF} facets={facets} />

      <div className="flex items-center justify-between gap-3">
        <p role="status" className="text-sm text-muted">{list.loading ? "Loading..." : `${list.total.toLocaleString()} ${list.total === 1 ? "professor" : "professors"}`}</p>
        {filtered && <Button onClick={clear}>Clear filters</Button>}
      </div>

      {list.loading ? <ResultsSkeleton /> : list.error ? <ErrorBox error={list.error} onRetry={list.reload} /> : list.items.length === 0 ? (
        filtered ? (
          <Empty>No professors match these filters. Try removing some, or search a university or country above to add more.</Empty>
        ) : (
          <div className="flex flex-col items-center gap-3">
            <Empty><Users className="mx-auto mb-2 size-6" aria-hidden="true" />No professors yet. Choose a university or a country above and press "Find professors" to build the directory.</Empty>
            <Button variant="primary" onClick={() => document.getElementById("disc-mode")?.focus()}>Run discovery</Button>
          </div>
        )
      ) : (
        <>
          <ul className="grid gap-3 lg:grid-cols-2" aria-label="Professors">
            {list.items.map((p) => <ProfessorCard key={p.id} p={p} university={p.university_id != null ? universities.get(String(p.university_id)) : undefined} onOpen={onOpen} />)}
          </ul>
          {list.moreError && <ErrorBox error={list.moreError} onRetry={() => void list.loadMore()} />}
          {list.items.length < list.total && (
            <div className="flex justify-center"><Button disabled={list.loadingMore} onClick={() => void list.loadMore()}>{list.loadingMore ? "Loading..." : `Load more (${list.items.length} of ${list.total})`}</Button></div>
          )}
        </>
      )}
    </div>
  );
}

