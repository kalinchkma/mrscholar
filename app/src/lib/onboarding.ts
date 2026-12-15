import { apiFetch, apiJson, ApiError } from "./api";
import type { InterestProfile, InterestProfileIn, Page, Profile, ProfileIn } from "./types";

export const ONBOARDING_KEY = "onboarding_done";

export interface OnboardingAnswers {
  opportunityTypes: string[];
  fields: string[];
  topics: string[];
  /** Legacy single funding need. Ignored when `fundingTypes` is given. */
  fundingNeed?: InterestProfileIn["funding_need"];
  /** Funding types sent as funding_types (the server derives funding_need). */
  fundingTypes?: string[];
  tiers?: string[];
  freeOnly: boolean;
  countries: string[];
  nationalities: string[];
  degree: string;
  /** Changed target universities. Omit (or null) to leave the targets untouched; [] returns to automatic. */
  targetIds?: number[] | null;
}

const json = (body: unknown): RequestInit => ({
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

/** Save onboarding answers: profile (PUT /profile), interest profile (POST /interest-profiles), done flag. */
export async function saveOnboarding(a: OnboardingAnswers): Promise<InterestProfile> {
  const current = await apiJson<Profile>("/profile");
  const nationalities = a.nationalities.map((n) => n.trim()).filter(Boolean);
  const profile: ProfileIn = {
    cgpa: current.cgpa,
    cgpa_scale: current.cgpa_scale,
    degree: a.degree.trim() || current.degree,
    experience_notes: current.experience_notes,
    experience_years: current.experience_years,
    nationalities: nationalities.length ? nationalities : (current.nationalities ?? []),
    nationality: nationalities[0] ?? current.nationality,
    start_year: current.start_year,
    tests: current.tests,
  };
  await apiJson<Profile>("/profile", { method: "PUT", ...json(profile) });

  const interest: Omit<InterestProfileIn, "funding_need"> & { funding_need?: InterestProfileIn["funding_need"]; funding_types?: string[] } = {
    name: "My interests",
    active: true,
    countries: a.countries,
    fields: a.fields,
    topics: a.topics,
    opportunity_types: a.opportunityTypes,
    tiers: a.tiers ?? [],
    free_only: a.freeOnly,
    ...(a.fundingTypes ? { funding_types: a.fundingTypes } : { funding_need: a.fundingNeed ?? "partial_ok" }),
  };
  const created = await apiJson<InterestProfile>("/interest-profiles", { method: "POST", ...json(interest) });
  if (a.targetIds) await apiJson("/targets/universities", { method: "PUT", ...json({ ids: a.targetIds }) });
  await markOnboardingDone();
  return created;
}

/** Kick off automatic discovery (POST /automation/bootstrap). Never throws: returns the started kinds, or [] on failure. */
export async function startDiscovery(): Promise<string[]> {
  try {
    const res = await apiJson<{ started: string[]; skipped: string[] }>("/automation/bootstrap", { method: "POST" });
    return res.started;
  } catch {
    return [];
  }
}

export async function markOnboardingDone(): Promise<void> {
  await apiJson(`/settings/${ONBOARDING_KEY}`, { method: "PUT", ...json({ value: "true" }) });
}

/** True when this is the first launch: no done flag, no interest profile and an empty profile. */
export async function needsOnboarding(): Promise<boolean> {
  const flag = await apiFetch(`/settings/${ONBOARDING_KEY}`);
  if (flag.ok) return false;
  if (flag.status !== 404) throw new ApiError(flag.status, `/settings/${ONBOARDING_KEY} returned HTTP ${flag.status}`);
  const [ips, profile] = await Promise.all([
    apiJson<Page<InterestProfile>>("/interest-profiles?limit=1"),
    apiJson<Profile>("/profile"),
  ]);
  const hasProfile = !!(profile.degree || profile.nationality || profile.nationalities?.length || profile.cgpa || profile.experience_notes);
  return ips.total === 0 && !hasProfile;
}

export async function loadActiveInterest(): Promise<InterestProfile | null> {
  const page = await apiJson<Page<InterestProfile>>("/interest-profiles?active=true&limit=1");
  return page.items[0] ?? null;
}
