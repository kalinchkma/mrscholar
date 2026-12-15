// Hand-written types mirroring app/src/lib/api-schema.json (the backend OpenAPI schema).

export const OPPORTUNITY_TYPES = [
  "masters", "phd", "ra", "postdoc", "internship", "exchange", "short_course", "undergrad", "scholarship",
] as const;
export type OpportunityType = (typeof OPPORTUNITY_TYPES)[number];

export const FUNDING_TYPES = ["full", "partial", "tuition_only", "stipend", "self_funded", "unknown"] as const;
export type FundingType = (typeof FUNDING_TYPES)[number];

export const FUNDING_NEEDS = ["full_only", "partial_ok", "self_funded_ok"] as const;
export type FundingNeed = (typeof FUNDING_NEEDS)[number];

export const TIERS = ["top", "mid", "other"] as const;
export type Tier = (typeof TIERS)[number];

export const VERIFICATIONS = ["auto", "verified", "changed", "stale"] as const;
export type Verification = (typeof VERIFICATIONS)[number];

export const STAGES = ["interested", "preparing", "submitted", "interview", "accepted", "rejected"] as const;
export type ApplicationStage = (typeof STAGES)[number];

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface Deadline {
  id: number;
  date: string | null; // YYYY-MM-DD
  is_rolling: boolean;
  note: string | null;
  round: string | null;
}

export interface Opportunity {
  id: number;
  title: string;
  type: OpportunityType;
  status: "active" | "expired" | "archived";
  verification: Verification;
  country: string | null;
  university_id: number | null;
  university_name: string | null;
  university_tier: string | null;
  fields: string[];
  degree_levels: string[];
  funding_type: FundingType;
  amount_text: string | null;
  amount_value: number | null;
  amount_currency: string | null;
  app_fee_amount: number | null;
  app_fee_currency: string | null;
  fee_waiver: boolean;
  fee_waiver_text: string | null;
  description: string | null;
  intake: string | null;
  official_url: string | null;
  last_checked: string | null; // UTC datetime with Z
  first_seen: string;
  deadlines: Deadline[];
  documents: unknown[];
  eligibility: Record<string, unknown>;
  english_tests?: Record<string, unknown> | null;
  extracted_evidence?: Record<string, string> | null;
  how_to_apply?: string | null;
  apply_url?: string | null;
  duration?: string | null;
  match?: OpportunityMatch | null;
  sources?: OpportunitySource[];
  university?: OpportunityUniversity | null;
  similarity?: number;
}

export interface OpportunityUniversity {
  id: number;
  name: string;
  country: string | null;
  city: string | null;
  website: string | null;
  tier_overall: string | null;
}

export interface OpportunityMatch {
  score: number;
  reasons: { label: string; ok: boolean | null }[];
}

export interface OpportunitySource {
  id: number;
  name: string;
  url: string | null;
  found_url: string | null;
  last_checked: string | null;
  last_success: string | null;
}

export interface Change {
  id: number;
  opportunity_id: number;
  at: string;
  field: string;
  old_value: string | null;
  new_value: string | null;
}

export interface Profile {
  cgpa: number | null;
  cgpa_scale: number | null;
  degree: string | null;
  experience_notes: string | null;
  experience_years: number | null;
  nationality: string | null;
  nationalities: string[];
  start_year: number | null;
  tests: Record<string, unknown>;
  updated_at?: string;
}
export type ProfileIn = Omit<Profile, "updated_at">;

export interface InterestProfileIn {
  name: string;
  active: boolean;
  countries: string[];
  fields: string[];
  topics: string[];
  opportunity_types: string[];
  tiers: string[];
  free_only: boolean;
  funding_need: FundingNeed;
  /** Source of truth for funding; older stored profiles may lack it. */
  funding_types?: string[];
}
export interface InterestProfile extends InterestProfileIn {
  id: number;
}

export interface Step {
  title: string;
  done: boolean;
  due: string | null;
}
export interface ChecklistItem {
  name: string;
  done: boolean;
  note?: string | null;
}
export interface Application {
  id: number;
  opportunity_id: number;
  stage: ApplicationStage;
  notes: string | null;
  steps: Step[];
  documents: ChecklistItem[];
  created_at: string;
  updated_at: string;
}

export interface University {
  id: number;
  name: string;
  country: string | null;
}
export interface Webinar {
  id: number;
  title: string;
  starts_at: string;
  tz: string | null;
  registration_url: string | null;
  join_url: string | null;
  opportunity_id: number | null;
}
export interface RunLog {
  id: number;
  started: string;
  finished: string | null;
  sources_checked: number;
  new_count: number;
  changed_count: number;
  failed_count: number;
}
export interface CountItem {
  key: string;
  count: number;
}
export interface SummaryStats {
  total_active: number;
  by_country: CountItem[];
  by_funding_type: CountItem[];
  by_tier: CountItem[];
  free_vs_paid: CountItem[];
  by_deadline_month: CountItem[];
}
export interface Setting {
  key: string;
  value: string;
}

export type AcceptingStatus = "accepting" | "likely" | "unknown" | "not_accepting";
export type OutreachStatus = "draft" | "sent" | "replied_positive" | "replied_negative" | "no_reply";

export interface UniversityFull extends University {
  city: string | null;
  tier_overall: Tier | null;
}

export interface Professor {
  id: number;
  name: string;
  university_id: number | null;
  department: string | null;
  position: string | null;
  lab_name: string | null;
  lab_url: string | null;
  email: string | null;
  orcid: string | null;
  scholar_id: string | null;
  openalex_id: string | null;
  topics: string[];
  citations: number | null;
  h_index: number | null;
  accepting_status: AcceptingStatus;
  last_refreshed: string | null;
}
export type ProfessorPatch = Partial<Pick<Professor, "email" | "lab_url">>;

export interface Paper {
  id: number;
  title: string;
  authors: unknown[];
  year: number | null;
  venue: string | null;
  doi: string | null;
  oa_url: string | null;
  citations: number | null;
}

export interface Signal {
  id: number;
  professor_id: number;
  kind: string;
  text: string;
  source_url: string | null;
  observed_at: string;
}

export interface DiscoverIn {
  university_id: number;
  topics: string[];
  years?: number;
  max_authors?: number;
}
export interface DiscoverOut {
  authors_seen: number;
  created: number;
  updated: number;
  papers_created: number;
  papers_linked: number;
  professor_ids: number[];
}
/** Result of a finished professor_signals job. */
export interface ScanOut {
  accepting_status: string;
  signals_added: number;
  signal_ids: number[];
}

export interface Template {
  id: number;
  kind: string;
  name: string;
  subject: string | null;
  body: string;
  built_in: boolean;
}

export interface OutreachEmail {
  id: number;
  professor_id: number;
  template_id: number | null;
  subject: string;
  body: string;
  status: OutreachStatus;
  sent_at: string | null;
  follow_up_at: string | null;
  notes: string | null;
}
export type DraftOut = OutreachEmail & { gaps: string[] };
