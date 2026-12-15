import { Skeleton } from "@/components/ui/skeleton";
import { Card } from "../../components/ui";

/** Placeholder cards while a page of results loads. */
export function ResultsSkeleton({ count = 6, grid = true }: { count?: number; grid?: boolean }) {
  return (
    <div role="status" aria-label="Loading opportunities" className={grid ? "grid gap-3 lg:grid-cols-2" : "grid gap-3"}>
      {Array.from({ length: count }, (_, i) => (
        <Card key={i} className="flex flex-col gap-3">
          <Skeleton className="h-5 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
          <div className="flex gap-2">
            <Skeleton className="h-5 w-16" />
            <Skeleton className="h-5 w-20" />
            <Skeleton className="h-5 w-28" />
          </div>
        </Card>
      ))}
    </div>
  );
}
