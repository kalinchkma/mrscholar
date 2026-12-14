import { useEffect, useMemo, useState } from "react";
import { MultiSelect } from "@/components/MultiSelect";
import { SearchSelect } from "@/components/SearchSelect";
import type { UniversityHit } from "../../lib/choices";
import { useApiQuery } from "../../lib/hooks";
import type { MsOption } from "../../lib/multiselect";
import { universityOptions, universitySearchPath } from "../../lib/peopleOptions";

/**
 * University picker backed by server-side search, in one control. The typed text drives GET /universities/search
 * (debounced); selected universities stay listed even when a later search no longer returns them. A failed search
 * leaves the picker usable with the options it already has. `single` picks exactly one (value holds 0 or 1 ids).
 */
const NONE: MsOption[] = [];

export function UniversityPicker({ label, value, onChange, single = false, extra = NONE }: {
  label: string;
  value: string[];
  onChange: (v: string[]) => void;
  single?: boolean;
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
  const loading = hits.loading;
  return (
    <div className="flex flex-col gap-1.5">
      {single ? (
        <SearchSelect label={label} options={options} value={value[0] ?? ""} onChange={(v) => pick(v ? [v] : [])} onQuery={setText} loading={loading} required placeholder="Choose a university..." />
      ) : (
        <MultiSelect label={label} options={options} value={value} onChange={pick} onQuery={setText} loading={loading} placeholder="Choose..." />
      )}
      {hits.error && <span role="status" className="text-xs text-muted">Search is unavailable right now.</span>}
    </div>
  );
}
