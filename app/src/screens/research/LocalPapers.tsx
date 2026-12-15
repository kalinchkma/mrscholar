import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { useApiQuery } from "../../lib/hooks";
import { EMPTY_LOCAL, LOCAL_PAGE, localFilterError, localPapersPath, type LocalPaperFilters } from "../../lib/researchExtras";
import type { LocalPaper } from "../../lib/types-research";
import type { Page } from "../../lib/types";
import { SafeLink } from "../../components/SafeLink";
import { Button, Card, Empty, ErrorBox, Loading, Pager, TextField } from "../../components/ui";
import { InlineError } from "../parts";

/** Papers already collected on this computer, with text, year and professor filters. Works offline. */
export function LocalPapers({ onProfessor }: { onProfessor: (id: number) => void }) {
  const [draft, setDraft] = useState<LocalPaperFilters>(EMPTY_LOCAL);
  const [applied, setApplied] = useState<LocalPaperFilters>(EMPTY_LOCAL);
  const problem = localFilterError(draft);
  const list = useApiQuery<Page<LocalPaper>>(localPapersPath(applied));
  const set = <K extends keyof LocalPaperFilters>(k: K, v: LocalPaperFilters[K]) => setDraft({ ...draft, [k]: v });
  const filtered = Boolean(applied.q || applied.yearFrom || applied.yearTo || applied.professor);

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form role="search" aria-label="Search saved papers" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(e) => { e.preventDefault(); if (!problem) setApplied({ ...draft, offset: 0 }); }}>
          <TextField label="Words in title, abstract or authors" value={draft.q} onChange={(v) => set("q", v)} />
          <TextField label="Professor name" value={draft.professor} onChange={(v) => set("professor", v)} />
          <TextField label="Year from" type="number" value={draft.yearFrom} onChange={(v) => set("yearFrom", v)} />
          <TextField label="Year to" type="number" value={draft.yearTo} onChange={(v) => set("yearTo", v)} />
          <div className="flex flex-wrap gap-2 sm:col-span-2 lg:col-span-4">
            <Button type="submit" variant="primary" disabled={problem !== null}>Filter</Button>
            {filtered && <Button onClick={() => { setDraft(EMPTY_LOCAL); setApplied(EMPTY_LOCAL); }}>Clear filters</Button>}
          </div>
          {problem && <div className="sm:col-span-2 lg:col-span-4"><InlineError>{problem}</InlineError></div>}
        </form>
      </Card>
      <div aria-live="polite">
        {list.loading ? <Loading what="Loading saved papers" /> : list.error ? <ErrorBox error={list.error} onRetry={list.reload} /> : !list.data || list.data.items.length === 0 ? (
          <Empty>{filtered ? "No saved papers match these filters." : "No papers have been collected yet. Search for papers or refresh professors to fill this list."}</Empty>
        ) : (
          <>
            <p className="mb-3 text-sm font-medium text-muted">{list.data.total.toLocaleString()} paper{list.data.total === 1 ? "" : "s"}</p>
            <ul aria-label="Saved papers" className="grid gap-3">
              {list.data.items.map((p) => (
                <li key={p.id} className="rounded-lg border border-line bg-surface p-3 shadow-xs">
                  <p className="font-medium break-words">{p.title}</p>
                  <p className="text-sm text-muted break-words">
                    {[p.year, p.venue, p.citations != null ? `${p.citations.toLocaleString()} citations` : null].filter((x) => x != null && x !== "").join(" · ")}
                  </p>
                  {p.authors.length > 0 && <p className="text-sm break-words">{p.authors.slice(0, 8).join(", ")}{p.authors.length > 8 ? " and more" : ""}</p>}
                  <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
                    {p.professors.map((pr) => (
                      <button key={pr.id} type="button" className="text-accent underline underline-offset-2" title="Open professor profile" onClick={() => onProfessor(pr.id)}>{pr.name}</button>
                    ))}
                    {p.url && <SafeLink href={p.url} className="ml-auto inline-flex items-center gap-1"><ExternalLink className="size-3.5" aria-hidden="true" />Open paper</SafeLink>}
                  </div>
                </li>
              ))}
            </ul>
            <Pager total={list.data.total} limit={LOCAL_PAGE} offset={applied.offset} onChange={(o) => setApplied({ ...applied, offset: o })} />
          </>
        )}
      </div>
    </div>
  );
}
