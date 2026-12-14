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
export function buildRows(options: MsOption[], query: string, selected: string[], allowCustom: boolean): MsRow[] {
  const rows: MsRow[] = filterOptions(options, query, selected).map((option) => ({ kind: "option", option }));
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
