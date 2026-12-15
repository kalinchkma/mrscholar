import { useEffect, useMemo, useRef, useState } from "react";
import { LayoutGrid, List, Search, SlidersHorizontal, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useApiQuery } from "../lib/hooks";
import { countActiveFilters, EMPTY_FILTERS, filtersToQuery, resolveFilters, type OppFilters } from "../lib/filters";
import type { Application, Opportunity, Page, University } from "../lib/types";
import { DownloadButton } from "../components/DownloadButton";
import { Button, Empty, ErrorBox, Pager } from "../components/ui";
import { activeChips } from "./opportunities/chips";
import { FilterPanel } from "./opportunities/FilterPanel";
import { OppCard, type OppLayout } from "./opportunities/OppCard";
import { ResultsSkeleton } from "./opportunities/ResultsSkeleton";
import { SelectionBar } from "./opportunities/SelectionBar";
import { useBulkTrack } from "./opportunities/useBulkTrack";
import { useOppOptions } from "./opportunities/useOppOptions";
import { PageShell as PageBox, PageHeader } from "./parts";

const LIMIT = 25;
const SORTS = [
  { value: "deadline", label: "Deadline (soonest)" },
  { value: "newest", label: "Newest" },
  { value: "match", label: "Best match" },
];

export function Opportunities({
  filters,
  setFilters,
  defaults,
  onOpen,
}: {
  filters: OppFilters;
  setFilters: (f: OppFilters) => void;
  defaults: OppFilters;
  onOpen: (id: number) => void;
}) {
  const [offset, setOffset] = useState(0);
  const [showFilters, setShowFilters] = useState(false);
  const [layout, setLayout] = useState<OppLayout>("grid");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [q, setQ] = useState(filters.q);
  const set = <K extends keyof OppFilters>(k: K, v: OppFilters[K]) => {
    setOffset(0);
    setFilters({ ...filters, [k]: v, ...(k === "countries" ? { include_unknown_country: false } : {}) });
  };
  const list = useApiQuery<Page<Opportunity>>(`/opportunities?${filtersToQuery(filters, { limit: LIMIT, offset })}`);
  const unis = useApiQuery<Page<University>>("/universities?limit=200");
  const apps = useApiQuery<Page<Application>>("/applications?limit=200");
  const active = countActiveFilters(filters);
  const emptyWithFilters = !!list.data && list.data.total === 0 && active > 0;
  const unfiltered = useApiQuery<Page<Opportunity>>(emptyWithFilters ? `/opportunities?limit=1` : null);
  const showAll = () => { setOffset(0); setFilters({ ...EMPTY_FILTERS, sort: filters.sort }); };
  const opts = useOppOptions();
  const universities = useMemo(() => (unis.data?.items ?? []).map((u) => ({ value: String(u.id), label: u.name })), [unis.data]);
  const chips = useMemo(() => activeChips(filters, { ...opts, universities }), [filters, opts, universities]);
  const trackedIds = useMemo(() => new Set((apps.data?.items ?? []).map((a) => a.opportunity_id)), [apps.data]);

  const bulk = useBulkTrack((r) => {
    // Keep only the ones that failed selected, so "Track selected" retries exactly those.
    setSelected(new Set(r.failedIds));
    apps.reload();
  });

  // Interest defaults hold field/country names; turn them into vocab ids / ISO codes once the vocabulary is known.
  useEffect(() => {
    if (!opts.vocab) return;
    const next = resolveFilters(filters, opts.vocab);
    if (next !== filters) setFilters(next);
  }, [opts.vocab, filters, setFilters]);

  // Search box: typing is local, the filter updates shortly after the last key. External changes (clear all) flow back in.
  const setRef = useRef(set);
  useEffect(() => {
    setRef.current = set;
  });
  const lastSent = useRef(filters.q);
  useEffect(() => {
    if (filters.q !== lastSent.current) {
      lastSent.current = filters.q;
      setQ(filters.q);
    }
  }, [filters.q]);
  useEffect(() => {
    if (q === lastSent.current) return;
    const t = setTimeout(() => {
      lastSent.current = q;
      setRef.current("q", q);
    }, 300);
    return () => clearTimeout(t);
  }, [q]);

  const items = list.data?.items ?? [];
  const pageIds = items.map((o) => o.id);
  const allOnPage = pageIds.length > 0 && pageIds.every((id) => selected.has(id));
  const toggle = (id: number, on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });
  const toggleAll = () =>
    setSelected((s) => {
      const n = new Set(s);
      pageIds.forEach((id) => (allOnPage ? n.delete(id) : n.add(id)));
      return n;
    });
  const clearAll = () => { setOffset(0); setQ(""); lastSent.current = ""; setFilters({ ...EMPTY_FILTERS, sort: filters.sort }); };

  return (
    <PageBox>
      <PageHeader
        eyebrow="Opportunities"
        title="Opportunities"
        subtitle="Scholarships, programmes and research positions. Filter by what matters to you, select several and track them in one step."
        actions={<DownloadButton path={`/export/opportunities.csv?${filtersToQuery(filters)}`} fallbackName="opportunities.csv">Export CSV</DownloadButton>}
      />
      <form role="search" aria-label="Filter opportunities" onSubmit={(e) => e.preventDefault()} className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-56 flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <Input
              type="search"
              aria-label="Search opportunities"
              className="min-h-9 border-border pl-9"
              placeholder="Search title, university, topic"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          <Button aria-expanded={showFilters} aria-controls="opp-filter-panel" onClick={() => setShowFilters((v) => !v)}>
            <SlidersHorizontal aria-hidden="true" />
            Filters{active > 0 ? ` (${active})` : ""}
          </Button>
          <Select value={filters.sort} onValueChange={(v) => set("sort", v as OppFilters["sort"])}>
            <SelectTrigger aria-label="Sort by" className="min-h-9 w-48 border-border">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {SORTS.map((s) => <SelectItem key={s.value} value={s.value}>{s.label}</SelectItem>)}
            </SelectContent>
          </Select>
          <div role="group" aria-label="Layout" className="flex">
            <Button aria-label="Grid view" aria-pressed={layout === "grid"} className="rounded-r-none" variant={layout === "grid" ? "primary" : "secondary"} onClick={() => setLayout("grid")}>
              <LayoutGrid aria-hidden="true" />
            </Button>
            <Button aria-label="List view" aria-pressed={layout === "list"} className="rounded-l-none border-l-0" variant={layout === "list" ? "primary" : "secondary"} onClick={() => setLayout("list")}>
              <List aria-hidden="true" />
            </Button>
          </div>
        </div>
        {showFilters && (
          <div id="opp-filter-panel">
            <FilterPanel filters={filters} set={set} opts={opts} universities={universities} />
            <div className="mt-3">
              <Button onClick={() => { setOffset(0); setQ(defaults.q); lastSent.current = defaults.q; setFilters(defaults); }}>Reset to my interests</Button>
            </div>
          </div>
        )}
        {chips.length > 0 && (
          <ul aria-label="Active filters" className="flex flex-wrap items-center gap-2">
            {chips.map((c) => (
              <li key={c.key} className="list-none">
                <button
                  type="button"
                  aria-label={`Remove filter ${c.text}`}
                  onClick={() => { setOffset(0); setFilters(c.remove(filters)); }}
                  className="inline-flex items-center gap-1 rounded-full border border-line bg-accent-soft px-2.5 py-1 text-xs font-medium text-fg outline-none hover:border-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  {c.text}
                  <X className="size-3" aria-hidden="true" />
                </button>
              </li>
            ))}
            <li className="list-none"><Button className="min-h-7 px-2 text-xs" onClick={clearAll}>Clear all</Button></li>
          </ul>
        )}
      </form>

      <div aria-live="polite">
        {list.loading && <ResultsSkeleton grid={layout === "grid"} />}
        {list.error && <ErrorBox error={list.error} onRetry={list.reload} />}
        {list.data && (
          <>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-medium text-muted">
                <span className="text-fg">{list.data.total}</span> result{list.data.total === 1 ? "" : "s"}
                {active > 0 && ` with ${active} filter${active === 1 ? "" : "s"}`}
              </p>
              {items.length > 0 && (
                <Button className="min-h-8 text-xs" onClick={toggleAll}>{allOnPage ? "Unselect this page" : "Select this page"}</Button>
              )}
            </div>
            {items.length === 0 ? (
              <Empty>
                {active > 0 && (unfiltered.data?.total ?? 0) > 0 ? (
                  <>
                    <span className="mb-3 block">No opportunities match your {active} filter{active === 1 ? "" : "s"}, but {unfiltered.data?.total} exist without them.</span>
                    <Button onClick={showAll}>Show all opportunities</Button>
                  </>
                ) : (
                  "No opportunities match. Try clearing some filters."
                )}
              </Empty>
            ) : (
              <ul className={layout === "grid" ? "grid gap-3 lg:grid-cols-2" : "grid gap-3"}>
                {items.map((o) => (
                  <OppCard key={o.id} o={o} onOpen={onOpen} selected={selected.has(o.id)} onToggle={toggle} tracked={trackedIds.has(o.id)} layout={layout} />
                ))}
              </ul>
            )}
            <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </div>
      {bulk.message && (
        <p role={bulk.message.ok ? "status" : "alert"} className={bulk.message.ok ? "text-sm text-success" : "text-sm text-danger"}>
          {bulk.message.text}
          {!bulk.message.ok && selected.size > 0 && " The failed ones stay selected so you can try again."}
        </p>
      )}
      <SelectionBar count={selected.size}>
        <Button variant="primary" disabled={bulk.busy} onClick={() => void bulk.run([...selected])}>
          {bulk.busy ? "Tracking..." : `Track selected (${selected.size})`}
        </Button>
        <Button disabled={bulk.busy} onClick={() => { setSelected(new Set()); bulk.dismiss(); }}>Clear</Button>
      </SelectionBar>
    </PageBox>
  );
}
