import { Skeleton } from "@/components/ui/skeleton";

/** Placeholder shaped like the page while the opportunity loads. */
export function DetailSkeleton() {
  return (
    <div role="status" aria-busy="true" className="mx-auto w-full max-w-6xl">
      <span className="sr-only">Loading opportunity</span>
      <Skeleton className="mb-5 h-9 w-24" />
      <Skeleton className="mb-5 h-44 w-full" />
      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex flex-col gap-4"><Skeleton className="h-40" /><Skeleton className="h-32" /><Skeleton className="h-32" /></div>
        <div className="flex flex-col gap-4"><Skeleton className="h-40" /><Skeleton className="h-28" /></div>
      </div>
    </div>
  );
}
