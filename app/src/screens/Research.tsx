import { useState } from "react";
import { useApiQuery } from "../lib/hooks";
import type { Page } from "../lib/types";
import type { CollectionInfo } from "../lib/research";
import { Button, PageTitle } from "../components/ui";
import { CheckTab } from "./ResearchCheck";
import { CiteTab } from "./ResearchCite";
import { LibraryTab } from "./ResearchLibrary";
import { SearchTab, SimilarTab } from "./ResearchSearch";
import { ProfessorDetail } from "./ProfessorDetail";

const TABS = [
  { id: "search", label: "Search" },
  { id: "similar", label: "Similar" },
  { id: "library", label: "Library" },
  { id: "cite", label: "Cite" },
  { id: "check", label: "Check" },
] as const;
type TabId = (typeof TABS)[number]["id"];

export function Research() {
  const [tab, setTab] = useState<TabId>("search");
  const [profId, setProfId] = useState<number | null>(null);
  const cols = useApiQuery<Page<CollectionInfo>>("/library/collections?limit=200");
  const collections = cols.data?.items ?? [];

  if (profId !== null) return <ProfessorDetail key={profId} id={profId} onBack={() => setProfId(null)} />;
  const shared = { collections, onProfessor: setProfId, onSaved: cols.reload };
  return (
    <div>
      <PageTitle>Research</PageTitle>
      <div role="group" aria-label="Research views" className="mb-4 flex flex-wrap gap-2">
        {TABS.map((t) => (
          <Button key={t.id} variant={tab === t.id ? "primary" : "secondary"} aria-pressed={tab === t.id} onClick={() => setTab(t.id)}>{t.label}</Button>
        ))}
      </div>
      {tab === "search" ? <SearchTab {...shared} />
        : tab === "similar" ? <SimilarTab {...shared} />
        : tab === "library" ? <LibraryTab collections={collections} loading={cols.loading} error={cols.error} reload={cols.reload} onProfessor={setProfId} />
        : tab === "cite" ? <CiteTab collections={collections} onImported={cols.reload} />
        : <CheckTab collections={collections} />}
    </div>
  );
}
