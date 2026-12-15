import { daysUntil, formatDate, label, nextDeadline } from "../../lib/format";
import type { Opportunity } from "../../lib/types";

/** Days left below which a deadline is shown in the warning colour. */
export const SOON_DAYS = 14;

export type Phase = "closed" | "soon" | "open" | "rolling" | null;

export interface DeadlineInfo {
  date: string | null;
  days: number | null;
  rolling: boolean;
  phase: Phase;
}

/** Summarise the deadlines of an opportunity: next date, days left and an open/soon/closed phase. */
export function deadlineInfo(o: Opportunity, today: Date = new Date()): DeadlineInfo {
  const rolling = o.deadlines.some((d) => d.is_rolling);
  const date = nextDeadline(o.deadlines, today);
  const days = date ? daysUntil(date, today) : null;
  let phase: Phase = null;
  if (o.status !== "active") phase = "closed";
  else if (days !== null && days < 0 && !rolling) phase = "closed";
  else if (days !== null && days >= 0 && days < SOON_DAYS) phase = "soon";
  else if (days !== null && days >= 0) phase = "open";
  else if (rolling) phase = "rolling";
  return { date, days, rolling, phase };
}

export function amountText(o: Opportunity): string | null {
  if (o.amount_value != null) return `${o.amount_value.toLocaleString()} ${o.amount_currency ?? ""}`.trim();
  return o.amount_text || null;
}

export function knownFunding(o: Opportunity): string | null {
  return o.funding_type && o.funding_type !== "unknown" ? label(o.funding_type) : null;
}

export type FactKey = "deadline" | "amount" | "funding" | "level" | "country" | "duration";

export interface Fact {
  key: FactKey;
  title: string;
  value: string;
  sub?: string;
  tone?: "warn" | "muted";
}

/** Stat tiles for the key facts strip. Only facts that have data are returned. */
export function buildFacts(o: Opportunity, today: Date = new Date()): Fact[] {
  const facts: Fact[] = [];
  const dl = deadlineInfo(o, today);
  if (dl.date) {
    const d = dl.days ?? 0;
    facts.push({
      key: "deadline",
      title: "Deadline",
      value: formatDate(dl.date),
      sub: d < 0 ? "Passed" : d === 0 ? "Today" : `${d} ${d === 1 ? "day" : "days"} left`,
      tone: d >= 0 && d < SOON_DAYS ? "warn" : d < 0 ? "muted" : undefined,
    });
  } else if (dl.rolling) {
    facts.push({ key: "deadline", title: "Deadline", value: "Rolling", sub: "Applications reviewed as they arrive" });
  }
  const amount = amountText(o);
  if (amount) {
    facts.push({ key: "amount", title: "Amount", value: amount, sub: o.amount_value != null && o.amount_text && o.amount_text !== amount ? o.amount_text : undefined });
  }
  const funding = knownFunding(o);
  if (funding) facts.push({ key: "funding", title: "Funding", value: funding });
  if (o.degree_levels.length) facts.push({ key: "level", title: "Level", value: o.degree_levels.join(", ") });
  if (o.country) facts.push({ key: "country", title: "Country", value: o.country });
  if (o.duration) facts.push({ key: "duration", title: "Duration", value: o.duration });
  return facts;
}

/** Two-letter country codes become a flag emoji; anything else has no flag. */
export function flagEmoji(country: string | null): string | null {
  if (!country || !/^[A-Za-z]{2}$/.test(country)) return null;
  return [...country.toUpperCase()].map((c) => String.fromCodePoint(0x1f1e6 + c.charCodeAt(0) - 65)).join("");
}

const FIT_KEYWORDS: Record<string, string[]> = {
  nationalities: ["national", "citizen"],
  min_gpa: ["gpa", "cgpa", "grade"],
  degree_required: ["degree"],
  age_limit: ["age"],
  work_experience: ["experience"],
};

/** Find the profile-fit result (true, false, null) for a requirement, from the match reasons. */
export function fitFor(key: string, reasons: { label: string; ok: boolean | null }[] | undefined): boolean | null | undefined {
  if (!reasons) return undefined;
  const words = key.startsWith("english:") ? ["english", key.slice(8).toLowerCase()] : (FIT_KEYWORDS[key] ?? []);
  const hit = reasons.find((r) => words.some((w) => new RegExp(`\\b${w}`, "i").test(r.label)));
  return hit ? hit.ok : undefined;
}
