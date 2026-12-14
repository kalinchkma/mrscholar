import { useState } from "react";
import { useApiQuery } from "../lib/hooks";
import { countActiveFilters, EMPTY_FILTERS, filtersToQuery, type OppFilters } from "../lib/filters";
import { FUNDING_TYPE_OPTIONS, TIER_OPTIONS, TYPE_OPTIONS, VERIFICATION_OPTIONS } from "../lib/options";
import type { Opportunity, Page, University } from "../lib/types";
import { DownloadButton } from "../components/DownloadButton";
import { Button, Card, CheckField, Empty, ErrorBox, Loading, Pager, SelectField, TextField } from "../components/ui";
import { OppListCard, PageShell as PageBox, PageHeader } from "./parts";

const LIMIT = 25;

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
  const set = <K extends keyof OppFilters>(k: K, v: OppFilters[K]) => {
    setOffset(0);
    setFilters({ ...filters, [k]: v });
  };
  const list = useApiQuery<Page<Opportunity>>(`/opportunities?${filtersToQuery(filters, { limit: LIMIT, offset })}`);
  const unis = useApiQuery<Page<University>>("/universities?limit=200");
  const active = countActiveFilters(filters);

  return (
    <PageBox>
      <PageHeader
        title="Opportunities"
        subtitle="Scholarships, programmes and research positions. Filter by what matters to you, then open one to see the plan."
        actions={<DownloadButton path={`/export/opportunities.csv?${filtersToQuery(filters)}`} fallbackName="opportunities.csv">Export CSV</DownloadButton>}
      />
      <form role="search" aria-label="Filter opportunities" onSubmit={(e) => e.preventDefault()}>
        <Card className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <TextField label="Search" value={filters.q} onChange={(v) => set("q", v)} placeholder="Title, university, topic" />
          <SelectField label="Type" value={filters.type} onChange={(v) => set("type", v as OppFilters["type"])} options={TYPE_OPTIONS} />
          <TextField label="Field" value={filters.field} onChange={(v) => set("field", v)} />
          <TextField label="Country" value={filters.country} onChange={(v) => set("country", v)} />
          <SelectField label="Funding" value={filters.funding_type} onChange={(v) => set("funding_type", v as OppFilters["funding_type"])} options={FUNDING_TYPE_OPTIONS} />
          <SelectField label="University tier" value={filters.tier} onChange={(v) => set("tier", v as OppFilters["tier"])} options={TIER_OPTIONS} />
          <SelectField
            label="University"
            value={filters.university_id}
            onChange={(v) => set("university_id", v)}
            options={(unis.data?.items ?? []).map((u) => ({ value: String(u.id), label: u.name }))}
          />
          <SelectField label="Verification" value={filters.verification} onChange={(v) => set("verification", v as OppFilters["verification"])} options={VERIFICATION_OPTIONS} />
          <TextField label="Deadline from" type="date" value={filters.deadline_from} onChange={(v) => set("deadline_from", v)} />
          <TextField label="Deadline to" type="date" value={filters.deadline_to} onChange={(v) => set("deadline_to", v)} />
          <SelectField
            label="Sort by"
            value={filters.sort}
            onChange={(v) => set("sort", v as OppFilters["sort"])}
            options={[{ value: "deadline", label: "Deadline (soonest)" }, { value: "newest", label: "Newest" }]}
            any={null}
          />
          <div className="flex flex-col justify-end">
            <CheckField label="Free to apply" checked={filters.free_to_apply} onChange={(v) => set("free_to_apply", v)} />
          </div>
          <div className="flex flex-wrap gap-2 border-t border-line pt-3 sm:col-span-2 lg:col-span-4">
            <Button onClick={() => { setOffset(0); setFilters(defaults); }}>Reset to my interests</Button>
            <Button onClick={() => { setOffset(0); setFilters({ ...EMPTY_FILTERS }); }} disabled={active === 0}>
              Clear all
            </Button>
          </div>
        </Card>
      </form>

      <div aria-live="polite">
        {list.loading && <Loading />}
        {list.error && <ErrorBox error={list.error} onRetry={list.reload} />}
        {list.data && (
          <>
            <p className="mb-3 text-sm font-medium text-muted">
              {list.data.total} result{list.data.total === 1 ? "" : "s"}
              {active > 0 && ` with ${active} filter${active === 1 ? "" : "s"}`}
            </p>
            {list.data.items.length === 0 ? (
              <Empty>No opportunities match. Try clearing some filters.</Empty>
            ) : (
              <ul className="grid gap-3 lg:grid-cols-2">
                {list.data.items.map((o) => (
                  <OppListCard key={o.id} o={o} onOpen={onOpen} />
                ))}
              </ul>
            )}
            <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </div>
    </PageBox>
  );
}
