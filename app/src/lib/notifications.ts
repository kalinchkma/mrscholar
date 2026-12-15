import { useEffect } from "react";
import { apiJson } from "./api";
import { toIsoDate } from "./format";
import { daysLeftText, dueItems, plainTitle } from "./deadlineAlerts";
import { notificationsEnabled, notify } from "./notify";
import { inTauri } from "./tauri";
import type { Application, Opportunity, Page } from "./types";

/** Days before a deadline at which one notification fires. */
export const DEADLINE_THRESHOLDS = [1, 3, 7] as const;
export const STRONG_MATCH_SCORE = 80;
export const CHECK_INTERVAL_MS = 6 * 3_600_000;
const DEADLINE_KEY = "mrscholar.notif.deadlines";
const MATCH_KEY = "mrscholar.notif.matches";
const OPEN_STAGES = new Set(["interested", "preparing"]);

function loadSet(key: string): Set<string> | null {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(key) ?? "null");
    if (Array.isArray(raw)) return new Set(raw.filter((v): v is string => typeof v === "string"));
  } catch {
    /* corrupt or unavailable */
  }
  return null;
}

function saveSet(key: string, s: Set<string>): void {
  try {
    localStorage.setItem(key, JSON.stringify([...s]));
  } catch {
    /* storage unavailable */
  }
}

/** The smallest threshold (1, 3 or 7) that covers `days`; null when more than 7 days away. */
export function thresholdFor(days: number): number | null {
  return DEADLINE_THRESHOLDS.find((t) => days <= t) ?? null;
}

/** Notify once per tracked item and threshold (7, 3, 1 days). Returns how many were sent. */
export async function checkDeadlines(now: Date = new Date()): Promise<number> {
  if (!inTauri() || !notificationsEnabled()) return 0;
  const end = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 7);
  const [apps, opps] = await Promise.all([
    apiJson<Page<Application>>("/applications?limit=200"),
    apiJson<Page<Opportunity>>(`/opportunities?limit=200&sort=deadline&deadline_from=${toIsoDate(now)}&deadline_to=${toIsoDate(end)}`),
  ]);
  const tracked = new Set(apps.items.filter((a) => OPEN_STAGES.has(a.stage)).map((a) => a.opportunity_id));
  const sent = loadSet(DEADLINE_KEY) ?? new Set<string>();
  let count = 0;
  for (const item of dueItems(opps.items.filter((o) => tracked.has(o.id)), now)) {
    const t = thresholdFor(item.days);
    if (t === null) continue;
    const key = `${item.id}:${t}`;
    if (sent.has(key)) continue;
    if (!(await notify(plainTitle(item.title), daysLeftText(item.days)))) continue;
    sent.add(key);
    saveSet(DEADLINE_KEY, sent);
    count += 1;
  }
  return count;
}

/**
 * Notify once (one summary) about strong matches not seen before. The first check only records the
 * current ones, so enabling notifications does not flood the user. Returns how many new matches.
 */
export async function checkNewMatches(): Promise<number> {
  if (!inTauri() || !notificationsEnabled()) return 0;
  const page = await apiJson<Page<Opportunity>>("/opportunities?limit=50&sort=match");
  const strong = page.items.filter((o) => (o.match?.score ?? 0) >= STRONG_MATCH_SCORE);
  const seen = loadSet(MATCH_KEY);
  const all = new Set([...(seen ?? []), ...strong.map((o) => String(o.id))]);
  if (!seen) {
    saveSet(MATCH_KEY, all);
    return 0;
  }
  const fresh = strong.filter((o) => !seen.has(String(o.id)));
  if (fresh.length === 0) return 0;
  const first = plainTitle(fresh[0].title);
  const title = fresh.length === 1 ? "New strong match" : `${fresh.length} new strong matches`;
  const body = fresh.length === 1 ? first : `${first} and ${fresh.length - 1} more`;
  if (!(await notify(title, body))) return 0;
  saveSet(MATCH_KEY, all);
  return fresh.length;
}

/** Run both checks; errors are swallowed (notifications are best effort). */
export async function checkNotifications(): Promise<void> {
  await checkDeadlines().catch(() => undefined);
  await checkNewMatches().catch(() => undefined);
}

/** Send a test notification. Returns false when disabled, refused, or outside the desktop app. */
export function sendTestNotification(): Promise<boolean> {
  return notify("MrScholar", "Notifications are working.");
}

/** Check on start and every 6 hours while mounted. No-op outside Tauri. */
export function useNotifications(): void {
  useEffect(() => {
    if (!inTauri()) return;
    const run = () => void checkNotifications();
    run();
    const timer = setInterval(run, CHECK_INTERVAL_MS);
    return () => clearInterval(timer);
  }, []);
}
