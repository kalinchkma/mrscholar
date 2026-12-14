import { useMemo, useState } from "react";
import { MultiSelect } from "@/components/MultiSelect";
import type { UniversityHit } from "@/lib/choices";
import { universityOptions } from "@/lib/profileOptions";
import { useDebounced, useUniversitySearch } from "./hooks";

/**
 * Pick universities in one control: the text typed in the field drives a debounced server search.
 * `selected` holds university ids as strings; `initial` lets already-chosen universities show their names.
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

  return (
    <div className="flex flex-col gap-1.5">
      <MultiSelect label={label} options={options} value={selected} onChange={change} max={max} onQuery={setQ} loading={loading} placeholder="Choose universities..." />
      {error && <span role="status" className="text-xs text-muted">Could not search right now. Try again in a moment.</span>}
    </div>
  );
}
