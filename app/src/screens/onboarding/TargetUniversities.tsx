import { Button } from "@/components/ui/button";
import { UniversityPicker } from "./UniversityPicker";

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
  const unchanged = sameIds(selected, targets.ids);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted">
        {targets.auto ? "We picked these for you. Remove any you do not want, or add your own." : "These are your current target universities."}
      </p>
      <UniversityPicker label="Target universities" selected={selected} onChange={onChange} initial={targets.universities} />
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
