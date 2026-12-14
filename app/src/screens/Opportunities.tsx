import { useEffect, useState } from "react";
import { useApiQuery } from "../lib/hooks";
import { countActiveFilters, EMPTY_FILTERS, filtersToQuery, resolveFilters, type OppFilters } from "../lib/filters";
import { VERIFICATION_OPTIONS } from "../lib/options";
import type { Opportunity, Page, University } from "../lib/types";
import { DownloadButton } from "../components/DownloadButton";
import { MultiSelect } from "../components/MultiSelect";
import { Button, Card, CheckField, Empty, ErrorBox, Loading, Pager, SelectField, TextField } from "../components/ui";
import { useOppOptions } from "./opportunities/useOppOptions";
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
    setFilters({ ...filters, [k]: v, ...(k === "countries" ? { include_unknown_country: false } : {}) });
  };
  const list = useApiQuery<Page<Opportunity>>(`/opportunities?${filtersToQuery(filters, { limit: LIMIT, offset })}`);
  const unis = useApiQuery<Page<University>>("/universities?limit=200");
  const active = countActiveFilters(filters);
  const emptyWithFilters = !!list.data && list.data.total === 0 && active > 0;
  const unfiltered = useApiQuery<Page<Opportunity>>(emptyWithFilters ? `/opportunities?limit=1` : null);
  const showAll = () => { setOffset(0); setFilters({ ...EMPTY_FILTERS, sort: filters.sort }); };
  const opts = useOppOptions();

  // Interest defaults hold field/country names; turn them into vocab ids / ISO codes once the vocabulary is known.
  useEffect(() => {
    if (!opts.vocab) return;
    const next = resolveFilters(filters, opts.vocab);
    if (next !== filters) setFilters(next);
  }, [opts.vocab, filters, setFilters]);

  return (
    <PageBox>
      <PageHeader
        eyebrow="Opportunities"
        title="Opportunities"
        subtitle="Scholarships, programmes and research positions. Filter by what matters to you, then open one to see the plan."
        actions={<DownloadButton path={`/export/opportunities.csv?${filtersToQuery(filters)}`} fallbackName="opportunities.csv">Export CSV</DownloadButton>}
      />
      <form role="search" aria-label="Filter opportunities" onSubmit={(e) => e.preventDefault()}>
        <Card className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <TextField label="Search" value={filters.q} onChange={(v) => set("q", v)} placeholder="Title, university, topic" />
          <MultiSelect label="Type" options={opts.types} value={filters.types} onChange={(v) => set("types", v)} placeholder="Any type" />
          <MultiSelect label="Field" options={opts.fields} value={filters.fields} onChange={(v) => set("fields", v)} placeholder="Any field" />
          <MultiSelect label="Country" options={opts.countries} value={filters.countries} onChange={(v) => set("countries", v)} placeholder="Any country" />
          <MultiSelect label="Funding" options={opts.fundingTypes} value={filters.funding_types} onChange={(v) => set("funding_types", v)} placeholder="Any funding" />
          <MultiSelect label="Degree level" options={opts.degreeLevels} value={filters.degree_levels} onChange={(v) => set("degree_levels", v)} allowCustom placeholder="Any level" />
          <MultiSelect label="University tier" options={opts.tiers} value={filters.tiers} onChange={(v) => set("tiers", v)} placeholder="Any tier" />
          <MultiSelect label="Status" options={opts.statuses} value={filters.statuses} onChange={(v) => set("statuses", v)} placeholder="Any status" />
          <MultiSelect label="Source" options={opts.sources} value={filters.source_ids} onChange={(v) => set("source_ids", v)} placeholder="Any source" />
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
            options={[{ value: "deadline", label: "Deadline (soonest)" }, { value: "newest", label: "Newest" }, { value: "match", label: "Best match" }]}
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
