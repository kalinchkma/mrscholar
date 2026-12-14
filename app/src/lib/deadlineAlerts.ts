import { apiJson } from "./api";
import { daysUntil, toIsoDate } from "./format";
import { notificationsEnabled, notify } from "./notify";
import type { Application, Opportunity, Page } from "./types";

export const ALERT_WINDOW_DAYS = 7;
export const ALERT_INTERVAL_MS = 6 * 3_600_000;
export const MAX_TITLE_CHARS = 80;
const SENT_KEY = "mrscholar.deadlineAlertsSent";
/** Stages where a deadline still matters. */
const OPEN_STAGES = new Set(["interested", "preparing"]);

export interface DueItem {
  id: number;
  title: string;
  days: number;
}

function addDays(d: Date, n: number): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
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

function loadSent(day: string): Set<number> {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(SENT_KEY) ?? "null");
    if (raw && typeof raw === "object" && (raw as { day?: unknown }).day === day) {
      const ids = (raw as { ids?: unknown }).ids;
      if (Array.isArray(ids)) return new Set(ids.filter((i): i is number => typeof i === "number"));
    }
  } catch {
    /* corrupt or unavailable: start fresh */
  }
  return new Set();
}

function saveSent(day: string, ids: Set<number>): void {
  try {
    localStorage.setItem(SENT_KEY, JSON.stringify({ day, ids: [...ids] }));
  } catch {
    /* storage unavailable */
  }
}

/** Fetch tracked items due within 7 days and notify once per item per day. Returns how many were sent. */
export async function checkDeadlineAlerts(now: Date = new Date()): Promise<number> {
  if (!notificationsEnabled()) return 0;
  const today = toIsoDate(now);
  const [apps, opps] = await Promise.all([
    apiJson<Page<Application>>("/applications?limit=200"),
    apiJson<Page<Opportunity>>(
      `/opportunities?limit=200&sort=deadline&deadline_from=${today}&deadline_to=${toIsoDate(addDays(now, ALERT_WINDOW_DAYS))}`,
    ),
  ]);
  const tracked = new Set(apps.items.filter((a) => OPEN_STAGES.has(a.stage)).map((a) => a.opportunity_id));
  const sent = loadSent(today);
  let count = 0;
  for (const item of dueItems(opps.items.filter((o) => tracked.has(o.id)), now)) {
    if (sent.has(item.id)) continue;
    if (!(await notify(plainTitle(item.title), daysLeftText(item.days)))) continue;
    sent.add(item.id);
    saveSent(today, sent);
    count += 1;
  }
  return count;
}

/** Check now and then every 6 hours. Returns a function that stops it. Errors are swallowed (alerts are best effort). */
export function startDeadlineAlerts(): () => void {
  const run = () => void checkDeadlineAlerts().catch(() => undefined);
  run();
  const timer = setInterval(run, ALERT_INTERVAL_MS);
  return () => clearInterval(timer);
}
