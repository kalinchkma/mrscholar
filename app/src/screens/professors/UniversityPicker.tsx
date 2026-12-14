import { useEffect, useMemo, useState } from "react";
import { MultiSelect } from "@/components/MultiSelect";
import type { UniversityHit } from "../../lib/choices";
import { useApiQuery } from "../../lib/hooks";
import type { MsOption } from "../../lib/multiselect";
import { universityOptions, universitySearchPath } from "../../lib/peopleOptions";
import { TextField } from "../../components/ui";

/**
 * University picker backed by server-side search. The typed text drives GET /universities/search (debounced);
 * selected universities stay listed even when a later search no longer returns them. A failed search leaves
 * the picker usable with the options it already has.
 */
const NONE: MsOption[] = [];

export function UniversityPicker({ label, value, onChange, max, extra = NONE }: {
  label: string;
  value: string[];
  onChange: (v: string[]) => void;
  max?: number;
  extra?: MsOption[];
}) {
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<MsOption[]>([]);
  useEffect(() => {
    const t = setTimeout(() => setSearch(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const hits = useApiQuery<UniversityHit[]>(universitySearchPath(search));
  const options = useMemo(() => {
    const shown = new Map<string, MsOption>();
    for (const o of [...universityOptions(hits.data), ...extra]) shown.set(o.value, o);
    for (const o of chosen) if (value.includes(o.value) && !shown.has(o.value)) shown.set(o.value, o);
    return [...shown.values()];
  }, [hits.data, extra, chosen, value]);
  const pick = (v: string[]) => {
    const all = [...universityOptions(hits.data), ...extra, ...chosen];
    setChosen(v.flatMap((x) => all.filter((o) => o.value === x).slice(0, 1)));
    onChange(v);
  };
  return (
    <div className="flex flex-col gap-2">
      <TextField label={`Search ${label.toLowerCase()}`} value={text} onChange={setText} placeholder="Type part of a name" hint={hits.error ? "Search is unavailable right now." : undefined} />
      <MultiSelect label={label} options={options} value={value} onChange={pick} max={max} placeholder="Choose..." />
    </div>
  );
}
