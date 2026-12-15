import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { Empty } from "../../components/ui";
import type { AdvisorDocument } from "../../lib/advisor";
import { formatDateTime } from "../../lib/format";

/** History sidebar: saved documents, newest first. */
export function DocList({
  title,
  docs,
  loading,
  error,
  selectedId,
  emptyText,
  onSelect,
  onRetry,
}: {
  title: string;
  docs: AdvisorDocument[];
  loading: boolean;
  error: string;
  selectedId: number | null;
  emptyText: string;
  onSelect: (d: AdvisorDocument) => void;
  onRetry: () => void;
}) {
  return (
    <section aria-label={title} className="min-w-0">
      <h2 className="mb-2 font-mono text-xs tracking-[0.08em] text-muted uppercase">{title}</h2>
      {loading ? (
        <div role="status" aria-label="Loading history" className="space-y-2">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
        </div>
      ) : error ? (
        <div role="alert" className="space-y-2 text-sm text-danger">
          <p>{error}</p>
          <button type="button" className="underline" onClick={onRetry}>Try again</button>
        </div>
      ) : docs.length === 0 ? (
        <Empty>{emptyText}</Empty>
      ) : (
        <ul className="max-h-72 space-y-1 overflow-y-auto lg:max-h-[60vh]">
          {docs.map((d) => (
            <li key={d.id}>
              <button
                type="button"
                aria-current={d.id === selectedId ? "true" : undefined}
                onClick={() => onSelect(d)}
                className={cn(
                  "w-full min-w-0 rounded-lg border px-3 py-2 text-left text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                  d.id === selectedId ? "border-accent bg-surface-2" : "border-line bg-surface hover:bg-surface-2",
                )}
              >
                <span className="block truncate font-medium">{d.title}</span>
                <span className="block text-xs text-muted">{formatDateTime(d.created_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
