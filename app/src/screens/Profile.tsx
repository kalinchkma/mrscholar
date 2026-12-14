import { useState } from "react";
import { apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { MultiSelect } from "@/components/MultiSelect";
import { englishTestOf, fundingTypesOf, nationalityOptions, stringOptions, withEnglishTest, type InterestWithFunding } from "../lib/profileOptions";
import { useVocabOptions } from "./onboarding/hooks";
import type { Page, Profile as ProfileT, ProfileIn } from "../lib/types";
import { ErrorBox, Loading, PageTitle } from "../components/ui";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { InterestFields, useVocab, type InterestDraft } from "./onboarding/InterestFields";

const num = (s: string): number | null => (s.trim() === "" || Number.isNaN(Number(s)) ? null : Number(s));
const str = (n: number | null): string => (n === null ? "" : String(n));

function Field({ id, label, value, onChange, type, hint }: { id: string; label: string; value: string; onChange: (v: string) => void; type?: string; hint?: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} type={type} value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={hint ? `${id}-hint` : undefined} />
      {hint && <span id={`${id}-hint`} className="text-xs text-muted">{hint}</span>}
    </div>
  );
}

const yearOptions = (current: string) => {
  const y = new Date().getFullYear();
  return [current, ...Array.from({ length: 8 }, (_, i) => String(y + i))].filter((v, i, a) => v !== "" && a.indexOf(v) === i).map((v) => ({ value: v, label: v }));
};
const single = (v: string[]): string => v[v.length - 1] ?? "";

function ProfileForm({ initial, onSaved }: { initial: ProfileT; onSaved: () => void }) {
  const vocab = useVocab();
  const vo = useVocabOptions();
  const tests = vo?.english_tests ?? ["IELTS", "TOEFL", "Duolingo", "PTE", "Cambridge", "GRE"];
  const [eng, setEng] = useState(() => englishTestOf(initial.tests, tests));
  const [f, setF] = useState({
    nationality: initial.nationality ?? "",
    degree: initial.degree ?? "",
    cgpa: str(initial.cgpa),
    cgpa_scale: str(initial.cgpa_scale),
    experience_years: str(initial.experience_years),
    experience_notes: initial.experience_notes ?? "",
    start_year: str(initial.start_year),
  });
  const [state, setState] = useState<"idle" | "saving" | "saved" | Error>("idle");
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setState("saving");
    const body: ProfileIn = {
      nationality: f.nationality.trim() || null,
      degree: f.degree.trim() || null,
      cgpa: num(f.cgpa),
      cgpa_scale: num(f.cgpa_scale),
      experience_years: num(f.experience_years),
      experience_notes: f.experience_notes.trim() || null,
      start_year: num(f.start_year),
      tests: withEnglishTest(initial.tests, tests, eng.test, eng.score),
    };
    try {
      await apiJson<ProfileT>("/profile", jsonInit("PUT", body));
      setState("saved");
      onSaved();
    } catch (err) {
      setState(err instanceof Error ? err : new Error(String(err)));
    }
  }

  return (
    <form onSubmit={save}>
      <Card className="grid gap-3 border-line p-4 shadow-sm sm:grid-cols-2">
        <MultiSelect label="Nationality" options={nationalityOptions(vocab)} value={f.nationality ? [f.nationality] : []} onChange={(v) => set("nationality")(single(v))} max={1} allowCustom placeholder="Search countries..." />
        <MultiSelect label="Current degree" options={stringOptions(vo?.degree_levels)} value={f.degree ? [f.degree] : []} onChange={(v) => set("degree")(single(v))} max={1} allowCustom placeholder="Search degrees..." />
        <MultiSelect label="English test" options={stringOptions(tests)} value={eng.test ? [eng.test] : []} onChange={(v) => setEng({ ...eng, test: single(v) })} max={1} placeholder="Search tests..." />
        <Field id="pf-eng-score" label="English test score" type="number" value={eng.score} onChange={(score) => setEng({ ...eng, score })} />
        <Field id="pf-cgpa" label="CGPA" type="number" value={f.cgpa} onChange={set("cgpa")} />
        <Field id="pf-scale" label="CGPA scale" type="number" value={f.cgpa_scale} onChange={set("cgpa_scale")} hint="For example 4 or 5 or 10" />
        <Field id="pf-years" label="Years of experience" type="number" value={f.experience_years} onChange={set("experience_years")} />
        <MultiSelect label="Planned start year" options={yearOptions(f.start_year)} value={f.start_year ? [f.start_year] : []} onChange={(v) => set("start_year")(single(v))} max={1} allowCustom placeholder="Search years..." />
        <div className="sm:col-span-2"><Field id="pf-notes" label="Experience notes" value={f.experience_notes} onChange={set("experience_notes")} /></div>
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button type="submit" disabled={state === "saving"}>Save profile</Button>
          {state === "saved" && <span role="status" className="text-success">Saved</span>}
        </div>
        {state instanceof Error && <div className="sm:col-span-2"><ErrorBox error={state} /></div>}
      </Card>
    </form>
  );
}

function InterestForm({ initial, onSaved }: { initial: InterestWithFunding | null; onSaved: () => void }) {
  const vocab = useVocab();
  const [draft, setDraft] = useState<InterestDraft>({
    types: initial?.opportunity_types ?? [],
    fields: initial?.fields ?? [],
    topics: initial?.topics ?? [],
    countries: initial?.countries ?? [],
    fundingTypes: fundingTypesOf(initial),
    tiers: initial?.tiers ?? [],
    freeOnly: initial?.free_only ?? false,
  });
  const [state, setState] = useState<"idle" | "saving" | "saved" | Error>("idle");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setState("saving");
    const body = {
      name: initial?.name ?? "My interests",
      active: true,
      countries: draft.countries,
      fields: draft.fields,
      topics: draft.topics,
      opportunity_types: draft.types,
      tiers: draft.tiers,
      free_only: draft.freeOnly,
      funding_types: draft.fundingTypes,
    };
    try {
      if (initial) await apiJson(`/interest-profiles/${initial.id}`, jsonInit("PATCH", body));
      else await apiJson("/interest-profiles", jsonInit("POST", body));
      setState("saved");
      onSaved();
    } catch (err) {
      setState(err instanceof Error ? err : new Error(String(err)));
    }
  }

  return (
    <form onSubmit={save}>
      <Card className="flex flex-col gap-3 border-line p-4 shadow-sm">
        <InterestFields vocab={vocab} value={draft} onChange={(v) => { setDraft(v); if (state === "saved") setState("idle"); }} />
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={state === "saving"}>Save interests</Button>
          {state === "saved" && <span role="status" className="text-success">Saved. Your feed filters use these now.</span>}
        </div>
        {state instanceof Error && <ErrorBox error={state} />}
      </Card>
    </form>
  );
}

export function ProfileScreen({ onInterestChanged }: { onInterestChanged: () => void }) {
  const profile = useApiQuery<ProfileT>("/profile");
  const ips = useApiQuery<Page<InterestWithFunding>>("/interest-profiles?active=true&limit=1");
  return (
    <div>
      <PageTitle>Profile</PageTitle>
      <h2 className="mb-2 text-lg font-semibold">About you</h2>
      {profile.loading && <Loading />}
      {profile.error && <ErrorBox error={profile.error} onRetry={profile.reload} />}
      {profile.data && <ProfileForm initial={profile.data} onSaved={profile.reload} />}
      <h2 className="mt-8 mb-2 text-lg font-semibold">What you are looking for</h2>
      {ips.loading && <Loading />}
      {ips.error && <ErrorBox error={ips.error} onRetry={ips.reload} />}
      {ips.data && <InterestForm key={ips.data.items[0]?.id ?? "new"} initial={ips.data.items[0] ?? null} onSaved={() => { ips.reload(); onInterestChanged(); }} />}
    </div>
  );
}
