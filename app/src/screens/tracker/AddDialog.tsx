import { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { EMPTY_FILTERS, filtersToQuery } from "../../lib/filters";
import { useApiQuery } from "../../lib/hooks";
import type { Opportunity, Page } from "../../lib/types";
import { Button, Empty, ErrorBox } from "../../components/ui";
import { OppCard } from "../opportunities/OppCard";
import { ResultsSkeleton } from "../opportunities/ResultsSkeleton";
import { useBulkTrack } from "../opportunities/useBulkTrack";

/** Search opportunities and add several to the tracker at once. */
export function AddDialog({
  open,
  onOpenChange,
  trackedIds,
  onAdded,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  trackedIds: ReadonlySet<number>;
  onAdded: () => void;
}) {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  useEffect(() => {
    const t = setTimeout(() => setTerm(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);
  const list = useApiQuery<Page<Opportunity>>(open ? `/opportunities?${filtersToQuery({ ...EMPTY_FILTERS, q: term, sort: term ? "newest" : "deadline" }, { limit: 30 })}` : null);
  const bulk = useBulkTrack((r) => {
    setSelected(new Set(r.failedIds));
    onAdded();
  });
  const toggle = (id: number, on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });
  const items = list.data?.items ?? [];

  return (
    <Dialog open={open} onOpenChange={(v) => { onOpenChange(v); if (!v) { setSelected(new Set()); bulk.dismiss(); } }}>
      <DialogContent className="flex max-h-[85vh] flex-col sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Add opportunities to your tracker</DialogTitle>
          <DialogDescription>Search, tick as many as you like, then add them in one step. They start in Interested.</DialogDescription>
        </DialogHeader>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
          <Input type="search" aria-label="Search opportunities to add" className="min-h-9 border-border pl-9" placeholder="Title, university, topic" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto pr-1" aria-live="polite">
          {list.loading && <ResultsSkeleton count={4} grid={false} />}
          {list.error && <ErrorBox error={list.error} onRetry={list.reload} />}
          {list.data && items.length === 0 && <Empty>{term ? `No opportunities match "${term}".` : "No opportunities yet."}</Empty>}
          {items.length > 0 && (
            <ul className="grid gap-2">
              {items.map((o) => (
                <OppCard
                  key={o.id}
                  o={o}
                  layout="list"
                  tracked={trackedIds.has(o.id)}
                  selectable={!trackedIds.has(o.id)}
                  selected={selected.has(o.id)}
                  onToggle={toggle}
                  onOpen={(id) => { if (!trackedIds.has(id)) toggle(id, !selected.has(id)); }}
                />
              ))}
            </ul>
          )}
        </div>
        {bulk.message && (
          <p role={bulk.message.ok ? "status" : "alert"} className={bulk.message.ok ? "text-sm text-success" : "text-sm text-danger"}>{bulk.message.text}</p>
        )}
        <DialogFooter>
          <Button onClick={() => onOpenChange(false)}>Close</Button>
          <Button variant="primary" disabled={selected.size === 0 || bulk.busy} onClick={() => void bulk.run([...selected])}>
            {bulk.busy ? "Adding..." : `Add selected (${selected.size})`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
