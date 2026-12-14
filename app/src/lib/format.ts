/** Parse "YYYY-MM-DD" as a local calendar date (avoids the UTC off-by-one). */
export function parseDate(d: string): Date {
  const [y, m, day] = d.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, day ?? 1);
}

export function formatDate(d: string | null | undefined): string {
  if (!d) return "-";
  const date = parseDate(d.slice(0, 10));
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

/** Format a UTC datetime string (ends with Z) in the user's locale and time zone. */
export function formatDateTime(s: string | null | undefined): string {
  if (!s) return "-";
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return "-";
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function toIsoDate(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function daysUntil(date: string, today: Date = new Date()): number {
  const a = parseDate(date).getTime();
  const b = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
  return Math.round((a - b) / 86_400_000);
}

export function label(s: string): string {
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** Split "a, b, c" into trimmed non-empty items. */
export function splitList(s: string): string[] {
  return s.split(",").map((x) => x.trim()).filter(Boolean);
}

/** Next upcoming (or most recent) dated deadline of an opportunity. */
export function nextDeadline(deadlines: { date: string | null }[], today: Date = new Date()): string | null {
  const dates = deadlines.map((d) => d.date).filter((d): d is string => !!d).sort();
  if (!dates.length) return null;
  return dates.find((d) => daysUntil(d, today) >= 0) ?? dates[dates.length - 1];
}
