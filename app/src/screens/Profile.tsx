import { useState } from "react";
import { apiJson } from "../lib/api";
import { useApiQuery, jsonInit } from "../lib/hooks";
import { splitList } from "../lib/format";
import { FUNDING_NEED_OPTIONS, TYPE_OPTIONS } from "../lib/options";
import type { InterestProfile, InterestProfileIn, Page, Profile as ProfileT, ProfileIn } from "../lib/types";
import { Button, Card, CheckField, CheckGroup, ErrorBox, Loading, PageTitle, SelectField, TextField } from "../components/ui";

const num = (s: string): number | null => (s.trim() === "" || Number.isNaN(Number(s)) ? null : Number(s));
const str = (n: number | null): string => (n === null ? "" : String(n));

function ProfileForm({ initial, onSaved }: { initial: ProfileT; onSaved: () => void }) {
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
      tests: initial.tests,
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
      <Card className="grid gap-3 sm:grid-cols-2">
        <TextField label="Nationality" value={f.nationality} onChange={set("nationality")} />
        <TextField label="Current degree" value={f.degree} onChange={set("degree")} />
        <TextField label="CGPA" type="number" value={f.cgpa} onChange={set("cgpa")} />
        <TextField label="CGPA scale" type="number" value={f.cgpa_scale} onChange={set("cgpa_scale")} hint="For example 4 or 5 or 10" />
        <TextField label="Years of experience" type="number" value={f.experience_years} onChange={set("experience_years")} />
        <TextField label="Planned start year" type="number" value={f.start_year} onChange={set("start_year")} />
        <div className="sm:col-span-2"><TextField label="Experience notes" value={f.experience_notes} onChange={set("experience_notes")} /></div>
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button type="submit" variant="primary" disabled={state === "saving"}>Save profile</Button>
          {state === "saved" && <span role="status" className="text-success">Saved</span>}
        </div>
        {state instanceof Error && <div className="sm:col-span-2"><ErrorBox error={state} /></div>}
      </Card>
    </form>
  );
}

function InterestForm({ initial, onSaved }: { initial: InterestProfile | null; onSaved: () => void }) {
  const [types, setTypes] = useState<string[]>(initial?.opportunity_types ?? []);
  const [fields, setFields] = useState((initial?.fields ?? []).join(", "));
  const [topics, setTopics] = useState((initial?.topics ?? []).join(", "));
  const [countries, setCountries] = useState((initial?.countries ?? []).join(", "));
  const [need, setNeed] = useState<string>(initial?.funding_need ?? "partial_ok");
  const [free, setFree] = useState(initial?.free_only ?? false);
  const [state, setState] = useState<"idle" | "saving" | "saved" | Error>("idle");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setState("saving");
    const body: InterestProfileIn = {
      name: initial?.name ?? "My interests",
      active: true,
      countries: splitList(countries),
      fields: splitList(fields),
      topics: splitList(topics),
      opportunity_types: types,
      tiers: initial?.tiers ?? [],
      free_only: free,
      funding_need: need as InterestProfileIn["funding_need"],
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
      <Card className="flex flex-col gap-3">
        <CheckGroup legend="Opportunity types" options={TYPE_OPTIONS} value={types} onChange={setTypes} />
        <TextField label="Fields" value={fields} onChange={setFields} hint="Separate with commas" />
        <TextField label="Topics" value={topics} onChange={setTopics} hint="Separate with commas" />
        <TextField label="Countries" value={countries} onChange={setCountries} hint="Separate with commas. The first one is the default filter." />
        <SelectField label="Funding" value={need} onChange={setNeed} options={FUNDING_NEED_OPTIONS} any={null} />
        <CheckField label="Free to apply only" checked={free} onChange={setFree} />
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" disabled={state === "saving"}>Save interests</Button>
          {state === "saved" && <span role="status" className="text-success">Saved. Your feed filters use these now.</span>}
        </div>
        {state instanceof Error && <ErrorBox error={state} />}
      </Card>
    </form>
  );
}

export function ProfileScreen({ onInterestChanged }: { onInterestChanged: () => void }) {
  const profile = useApiQuery<ProfileT>("/profile");
  const ips = useApiQuery<Page<InterestProfile>>("/interest-profiles?active=true&limit=1");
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
