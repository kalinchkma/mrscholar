export type MsOption = { value: string; label: string; group?: string };

export type MsRow =
  | { kind: "option"; option: MsOption }
  | { kind: "custom"; value: string };

/** Options matching `query` (case-insensitive on label and value), excluding already selected ones. */
export function filterOptions(options: MsOption[], query: string, selected: string[]): MsOption[] {
  const q = query.trim().toLowerCase();
  return options.filter(
    (o) => !selected.includes(o.value) && (q === "" || o.label.toLowerCase().includes(q) || o.value.toLowerCase().includes(q)),
  );
}

/** True when `query` exactly matches (case-insensitive) an option label/value or a selected value. */
export function hasExactMatch(options: MsOption[], query: string, selected: string[]): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    options.some((o) => o.label.toLowerCase() === q || o.value.toLowerCase() === q) ||
    selected.some((v) => v.toLowerCase() === q)
  );
}

/** Flat list of rows shown in the popup: matching options, then an "Add" row when allowed. */
export function buildRows(options: MsOption[], query: string, selected: string[], allowCustom: boolean, serverSide = false): MsRow[] {
  // With server-side search the options already match the query, so only hide the selected ones.
  const shown = serverSide ? filterOptions(options, "", selected) : filterOptions(options, query, selected);
  const rows: MsRow[] = shown.map((option) => ({ kind: "option", option }));
  const q = query.trim();
  if (allowCustom && q && !hasExactMatch(options, q, selected)) rows.push({ kind: "custom", value: q });
  return rows;
}

/** Add a value unless it is empty, a duplicate, or `max` is reached. Returns the same array when unchanged. */
export function addValue(value: string[], v: string, max?: number): string[] {
  const t = v.trim();
  if (!t || value.includes(t)) return value;
  if (max !== undefined && value.length >= max) return value;
  return [...value, t];
}

export function removeValue(value: string[], v: string): string[] {
  return value.filter((x) => x !== v);
}

export function removeLast(value: string[]): string[] {
  return value.slice(0, -1);
}

/** Next highlighted index when moving by `delta`, wrapping around. -1 when there are no rows. */
export function moveIndex(current: number, delta: number, count: number): number {
  if (count <= 0) return -1;
  if (current < 0) return delta > 0 ? 0 : count - 1;
  return (current + delta + count) % count;
}

/** Longest query sent to a server-side search. */
export const MAX_SEARCH_QUERY = 100;

/** Query text for a server-side search: trimmed and capped. */
export const searchQuery = (q: string, max = MAX_SEARCH_QUERY): string => q.trim().slice(0, max);

/** Single-choice pick: the new value replaces the current one. Blank picks leave the value unchanged. */
export function pickSingle(current: string, v: string): string {
  const t = v.trim();
  return t || current;
}

/** Single-choice value as the array the shared row logic expects. */
export const singleAsList = (value: string): string[] => (value ? [value] : []);

/** Label shown in a single-select field: the option label, else the raw value, else "". */
export function singleLabel(options: MsOption[], value: string): string {
  return options.find((o) => o.value === value)?.label ?? value;
}

/** Consecutive rows that share a group heading, for one heading per run. */
export function groupRows(rows: MsRow[]): { heading?: string; rows: MsRow[] }[] {
  const out: { heading?: string; rows: MsRow[] }[] = [];
  for (const r of rows) {
    const heading = r.kind === "option" ? r.option.group : undefined;
    const last = out[out.length - 1];
    if (last && last.heading === heading) last.rows.push(r);
    else out.push({ heading, rows: [r] });
  }
  return out;
}
