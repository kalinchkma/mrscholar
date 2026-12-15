import { daysUntil } from "./format";
import type { Opportunity } from "./types";

export const ALERT_WINDOW_DAYS = 7;
export const MAX_TITLE_CHARS = 80;

export interface DueItem {
  id: number;
  title: string;
  days: number;
}

/** Replace control characters with spaces, collapse whitespace, trim to 80 characters. Plain text only. */
export function plainTitle(title: string): string {
  const spaced = Array.from(title, (c) => {
    const code = c.codePointAt(0) ?? 0;
    return code < 32 || code === 127 ? " " : c;
  }).join("");
  const chars = Array.from(spaced.replace(/\s+/g, " ").trim());
  return chars.length > MAX_TITLE_CHARS ? chars.slice(0, MAX_TITLE_CHARS - 1).join("").trimEnd() + "…" : chars.join("");
}

export function daysLeftText(days: number): string {
  return days === 0 ? "Deadline today" : days === 1 ? "1 day left" : `${days} days left`;
}

/** Items whose nearest deadline is 0..7 days away. Past deadlines and rolling/undated ones are excluded. */
export function dueItems(opps: Pick<Opportunity, "id" | "title" | "deadlines">[], today: Date): DueItem[] {
  const out: DueItem[] = [];
  for (const o of opps) {
    const days = o.deadlines
      .map((d) => d.date)
      .filter((d): d is string => !!d)
      .map((d) => daysUntil(d.slice(0, 10), today))
      .filter((n) => n >= 0 && n <= ALERT_WINDOW_DAYS)
      .sort((a, b) => a - b)[0];
    if (days !== undefined) out.push({ id: o.id, title: o.title, days });
  }
  return out.sort((a, b) => a.days - b.days || a.id - b.id);
}
