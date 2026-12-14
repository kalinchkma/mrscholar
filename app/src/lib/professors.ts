import { ApiError } from "./api";
import type { AcceptingStatus, OutreachEmail, OutreachStatus } from "./types";

export interface BodySegment {
  text: string;
  gap: boolean;
}

const GAP = /\[\[(?:WRITE THIS|FILL):?[^\]]*\]\]/g;

/** Placeholders the user still has to replace: [[WRITE THIS: ...]] and [[FILL: name]]. */
export function findGaps(text: string): string[] {
  return text.match(GAP) ?? [];
}

/** Split text into plain and gap parts so the gaps can be highlighted. Joining the parts gives the text back. */
export function splitGaps(text: string): BodySegment[] {
  const out: BodySegment[] = [];
  let last = 0;
  for (const m of text.matchAll(GAP)) {
    if (m.index > last) out.push({ text: text.slice(last, m.index), gap: false });
    out.push({ text: m[0], gap: true });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last), gap: false });
  return out;
}

// Plain ASCII addresses only: no whitespace, control characters or mailto-significant characters (? & # % , ; / etc.).
const SAFE_EMAIL = /^[\w.+'-]+@[\w-]+(?:\.[\w-]+)+$/;

export function isSafeEmail(email: string | null | undefined): email is string {
  return !!email && email.length <= 254 && SAFE_EMAIL.test(email);
}

/**
 * Build a mailto: link, or null when the address is missing or unsafe. Subject and body are
 * percent-encoded, so "?", "&" and line breaks in them cannot add headers (cc, bcc, ...).
 */
export function buildMailto(email: string | null | undefined, subject: string, body: string): string | null {
  if (!isSafeEmail(email)) return null;
  return `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

/** Plain-language message for a failed "Find professors" call. */
export function discoverErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 409) return "Another search is already running. Wait for it to finish, then try again.";
    if (e.status === 502) return "The research database (OpenAlex) could not be reached. Check your internet connection and try again later.";
    if (e.status === 422) return "Check the university and topics, then try again.";
    return `The search failed (HTTP ${e.status}).`;
  }
  return e instanceof Error ? e.message : "The search failed.";
}

/** Plain-language message for a failed lab page scan. */
export function scanErrorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 422) return "No lab page address is set. Enter a URL above and try again.";
    if (e.status === 502) return "The lab page could not be fetched.";
    return `The scan failed (HTTP ${e.status}).`;
  }
  return e instanceof Error ? e.message : "The scan failed.";
}

export const ACCEPTING_LABEL: Record<AcceptingStatus, { text: string; tone: "good" | "warn" | "bad" | "plain" }> = {
  accepting: { text: "Accepting students", tone: "good" },
  likely: { text: "Likely accepting", tone: "warn" },
  not_accepting: { text: "Not accepting", tone: "bad" },
  unknown: { text: "Unknown", tone: "plain" },
};

export const OUTREACH_STATUSES: OutreachStatus[] = ["draft", "sent", "no_reply", "replied_positive", "replied_negative"];

/** Follow-ups that are pending (sent, awaiting a reply) come first, soonest first; the rest follow, newest first. */
export function sortOutreach(items: OutreachEmail[]): OutreachEmail[] {
  const pending = (e: OutreachEmail) => !!e.follow_up_at && (e.status === "sent" || e.status === "no_reply");
  return [...items].sort((a, b) => {
    const pa = pending(a);
    const pb = pending(b);
    if (pa !== pb) return pa ? -1 : 1;
    if (pa && pb) return Date.parse(a.follow_up_at as string) - Date.parse(b.follow_up_at as string) || a.id - b.id;
    return b.id - a.id;
  });
}

/** Number of sent emails whose follow-up date is today or earlier. */
export function dueCount(items: OutreachEmail[], now: Date = new Date()): number {
  return items.filter((e) => (e.status === "sent" || e.status === "no_reply") && e.follow_up_at && Date.parse(e.follow_up_at) <= now.getTime() + 86_400_000 - 1).length;
}

/** "YYYY-MM-DD" (local date) to an ISO timestamp at 09:00 local time. */
export function dateToFollowUp(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1, 9).toISOString();
}
