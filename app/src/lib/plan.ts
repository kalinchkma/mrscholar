import { daysUntil, parseDate, toIsoDate } from "./format";

export interface PlanStep {
  stage: string;
  title: string;
  /** YYYY-MM-DD, counted back from the deadline. */
  date: string;
  overdue: boolean;
}

// Days before the deadline when each stage should be done. Rule-based and the same every time.
const OFFSETS: [string, string, number][] = [
  ["A", "Plan your application", 120],
  ["B", "Check eligibility", 105],
  ["C", "Language and aptitude tests", 90],
  ["D", "Contact professors", 75],
  ["E", "Prepare your documents", 45],
  ["F", "Fees and fee waivers", 21],
  ["G", "Submit through the portal", 7],
  ["H", "Scholarship forms", 7],
];

export function buildPlan(deadline: string | null, today: Date = new Date()): PlanStep[] {
  if (!deadline) return [];
  const end = parseDate(deadline);
  return OFFSETS.map(([stage, title, back]) => {
    const d = new Date(end.getFullYear(), end.getMonth(), end.getDate() - back);
    const date = toIsoDate(d);
    return { stage, title, date, overdue: daysUntil(date, today) < 0 };
  });
}
