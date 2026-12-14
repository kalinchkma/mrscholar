import { useMemo, useState } from "react";
import { MultiSelect } from "@/components/MultiSelect";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { UniversityHit } from "@/lib/choices";
import { MAX_QUERY, universityOptions } from "@/lib/profileOptions";
import { useDebounced, useUniversitySearch } from "./hooks";

/**
 * Pick universities by searching the server (debounced). `selected` holds university ids as strings;
 * `initial` lets already-chosen universities show their names.
 */
export function UniversityPicker({
  label, selected, onChange, initial = [], countries = [], max = 200,
}: { label: string; selected: string[]; onChange: (ids: string[]) => void; initial?: readonly UniversityHit[]; countries?: readonly string[]; max?: number }) {
  const [q, setQ] = useState("");
  const debounced = useDebounced(q, 250);
  const { hits, loading, error } = useUniversitySearch(debounced, countries);
  // Universities seen in earlier searches, remembered when the user changes the selection so labels survive new searches.
  const [seen, setSeen] = useState<UniversityHit[]>([]);
  const known = useMemo(() => new Map([...initial, ...seen, ...hits].map((u) => [String(u.id), u] as const)), [initial, seen, hits]);
  const options = universityOptions(hits, known, selected);
  const change = (ids: string[]) => {
    setSeen([...seen, ...hits]);
    onChange(ids);
  };
  const inputId = `uni-search-${label.replace(/\W+/g, "-").toLowerCase()}`;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={inputId}>Search universities by name</Label>
        <Input id={inputId} value={q} maxLength={MAX_QUERY} onChange={(e) => setQ(e.target.value)} placeholder="Type a name, then pick from the list below" />
        <span role="status" className="text-xs text-muted">
          {loading ? "Searching..." : error ? "Could not search right now. Try again in a moment." : `${hits.length} found`}
        </span>
      </div>
      <MultiSelect label={label} options={options} value={selected} onChange={change} max={max} placeholder="Choose universities..." />
    </div>
  );
}
