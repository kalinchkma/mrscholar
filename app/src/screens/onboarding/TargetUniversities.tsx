import { useMemo } from "react";
import { MultiSelect } from "@/components/MultiSelect";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useApiQuery } from "@/lib/hooks";
import { ErrorBox } from "@/components/ui";

interface UniBrief {
  id: number;
  name: string;
  country: string | null;
  city: string | null;
  tier: string | null;
}
export interface Targets {
  ids: number[];
  universities: UniBrief[];
  auto: boolean;
}

const sameIds = (a: string[], b: number[]) => a.length === b.length && a.every((x, i) => x === String(b[i]));

/** Suggested target universities; `selected` holds university ids as strings. */
export function TargetUniversities({
  targets, selected, onChange,
}: { targets: Targets; selected: string[]; onChange: (ids: string[]) => void }) {
  const all = useApiQuery<{ items: UniBrief[] }>("/universities?enabled=true&limit=200");
  const options = useMemo(() => {
    const byId = new Map<number, UniBrief>();
    for (const u of [...targets.universities, ...(all.data?.items ?? [])]) byId.set(u.id, u);
    return [...byId.values()].map((u) => ({
      value: String(u.id),
      label: u.country ? `${u.name} (${u.country})` : u.name,
    }));
  }, [targets, all.data]);

  const unchanged = sameIds(selected, targets.ids);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted">
        {targets.auto ? "We picked these for you. Remove any you do not want, or add your own." : "These are your current target universities."}
      </p>
      {all.loading && <Skeleton className="h-9 w-full" />}
      {all.error && <ErrorBox error={all.error} onRetry={all.reload} />}
      <MultiSelect label="Target universities" options={options} value={selected} onChange={onChange} max={200} placeholder="Search universities..." />
      {!unchanged && (
        <div>
          <Button type="button" variant="outline" size="sm" onClick={() => onChange(targets.ids.map(String))}>
            Use these suggestions
          </Button>
        </div>
      )}
    </div>
  );
}
