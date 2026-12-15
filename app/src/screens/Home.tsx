import { useApiQuery } from "../lib/hooks";
import { filtersToQuery, type OppFilters } from "../lib/filters";
import { formatDateTime } from "../lib/format";
import type { Opportunity, Page, Webinar } from "../lib/types";
import { OpportunityCard } from "../components/OpportunityCard";
import { SafeLink } from "../components/SafeLink";
import { AutomationCard } from "./home/AutomationCard";
import { Button, Card, Empty, ErrorBox, Loading } from "../components/ui";
import { PageHeader } from "../components/PageHeader";

function Feed({ title, path, onOpen, emptyText }: { title: string; path: string; onOpen: (id: number) => void; emptyText: string }) {
  const q = useApiQuery<Page<Opportunity>>(path);
  return (
    <section aria-label={title} className="mb-8">
      <h2 className="mb-2 text-lg font-semibold">
        {title}
        {q.data && <span className="ml-2 text-sm font-normal text-muted">({q.data.total})</span>}
      </h2>
      {q.loading && <Loading />}
      {q.error && <ErrorBox error={q.error} onRetry={q.reload} />}
      {q.data && (q.data.items.length === 0 ? <Empty>{emptyText}</Empty> : (
        <ul className="grid gap-3 lg:grid-cols-2">
          {q.data.items.map((o) => (
            <OpportunityCard key={o.id} o={o} onOpen={onOpen} />
          ))}
        </ul>
      ))}
    </section>
  );
}

export function Home({ filters, onOpen, onBrowse, onOpenSources }: { filters: OppFilters; onOpen: (id: number) => void; onBrowse: () => void; onOpenSources?: () => void }) {
  // The feed uses the interest-based defaults, but not the search box or sort.
  const base = { ...filters, q: "" };
  const webinars = useApiQuery<Page<Webinar>>(`/webinars?limit=5&starts_from=${encodeURIComponent(new Date().toISOString())}`);
  return (
    <div>
      <PageHeader eyebrow="Your overview" title="Home" actions={<Button onClick={onBrowse}>Browse all opportunities</Button>} />
      <AutomationCard onOpenSources={onOpenSources} />
      <Feed title="Closing soon" path={`/opportunities/closing-soon?${filtersToQuery({ ...base, sort: "deadline" }, { days: 14, limit: 6 })}`} onOpen={onOpen} emptyText="Nothing closes in the next 14 days with your filters." />
      <Feed title="New this week" path={`/opportunities/new?${filtersToQuery({ ...base, sort: "newest" }, { days: 7, limit: 6 })}`} onOpen={onOpen} emptyText="No new opportunities this week with your filters." />
      <Feed title="Free to apply" path={`/opportunities?${filtersToQuery({ ...base, free_to_apply: true, sort: "deadline" }, { limit: 6, status: "active" })}`} onOpen={onOpen} emptyText="No free-to-apply opportunities match your filters." />
      <section aria-label="Upcoming webinars">
        <h2 className="mb-2 text-lg font-semibold">Upcoming webinars</h2>
        {webinars.loading && <Loading />}
        {webinars.error && <ErrorBox error={webinars.error} onRetry={webinars.reload} />}
        {webinars.data && (webinars.data.items.length === 0 ? <Empty>No webinars scheduled.</Empty> : (
          <Card>
            <ul className="space-y-2">
              {webinars.data.items.map((w) => (
                <li key={w.id}>
                  <span className="font-medium">{w.title}</span> <span className="text-muted">{formatDateTime(w.starts_at)}</span>{" "}
                  {w.registration_url && <SafeLink href={w.registration_url}>Register</SafeLink>}
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </section>
    </div>
  );
}
