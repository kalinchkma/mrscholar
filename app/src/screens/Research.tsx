import { useState } from "react";
import { useApiQuery } from "../lib/hooks";
import type { Page } from "../lib/types";
import type { CollectionInfo } from "../lib/research";
import { topicSearchPreset, type SearchPreset } from "../lib/researchExtras";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader, PageShell } from "./parts";
import { CheckTab } from "./ResearchCheck";
import { CiteTab } from "./ResearchCite";
import { LibraryTab } from "./ResearchLibrary";
import { SearchTab, SimilarTab } from "./ResearchSearch";
import { ProfessorDetail } from "./ProfessorDetail";
import { AuthorsTab } from "./research/AuthorsTab";
import { LocalPapers } from "./research/LocalPapers";
import { TrendsPanel } from "./research/TrendsPanel";

const TABS = [
  { id: "search", label: "Search" },
  { id: "authors", label: "Authors" },
  { id: "similar", label: "Similar" },
  { id: "library", label: "Library" },
  { id: "local", label: "Saved papers" },
  { id: "cite", label: "Cite" },
  { id: "check", label: "Check" },
  { id: "trends", label: "Trends" },
] as const;
type TabId = (typeof TABS)[number]["id"];

export function Research() {
  const [tab, setTab] = useState<TabId>("search");
  const [profId, setProfId] = useState<number | null>(null);
  const [author, setAuthor] = useState("");
  const [preset, setPreset] = useState<{ value: SearchPreset; n: number } | null>(null);
  const cols = useApiQuery<Page<CollectionInfo>>("/library/collections?limit=200");
  const collections = cols.data?.items ?? [];

  if (profId !== null) return <ProfessorDetail key={profId} id={profId} onBack={() => setProfId(null)} />;
  const shared = { collections, onProfessor: setProfId, onSaved: cols.reload };
  return (
    <PageShell>
      <PageHeader eyebrow="Research" title="Research" subtitle="Search papers and authors, build a library, format citations and check your references." />
      <Tabs value={tab} onValueChange={(v) => { setPreset(null); setTab(v as TabId); }}>
        <TabsList aria-label="Research views" className="h-auto max-w-full flex-wrap justify-start">
          {TABS.map((t) => (
            <TabsTrigger key={t.id} value={t.id}>{t.label}</TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value={tab} className="mt-2">
          {tab === "search" ? <SearchTab key={`${author}|${preset?.n ?? 0}`} {...shared} initialAuthor={author} preset={preset?.value} />
            : tab === "authors" ? <AuthorsTab onProfessor={setProfId} onPapers={(n) => { setPreset(null); setAuthor(n); setTab("search"); }} />
            : tab === "trends" ? <TrendsPanel onSearch={(topic, fieldId) => { setAuthor(""); setPreset({ value: topicSearchPreset(topic, fieldId), n: (preset?.n ?? 0) + 1 }); setTab("search"); }} />
            : tab === "similar" ? <SimilarTab {...shared} />
            : tab === "library" ? <LibraryTab collections={collections} loading={cols.loading} error={cols.error} reload={cols.reload} onProfessor={setProfId} />
            : tab === "local" ? <LocalPapers onProfessor={setProfId} />
            : tab === "cite" ? <CiteTab collections={collections} onImported={cols.reload} />
            : <CheckTab collections={collections} />}
        </TabsContent>
      </Tabs>
    </PageShell>
  );
}
