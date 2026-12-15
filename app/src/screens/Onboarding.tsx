import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { ErrorBox } from "../components/ui";
import { markOnboardingDone, saveOnboarding, startDiscovery } from "../lib/onboarding";
import { apiJson } from "../lib/api";
import { nationalityOptions, previewPath, stringOptions } from "../lib/profileOptions";
import { SearchSelect } from "@/components/SearchSelect";
import { MultiSelect } from "@/components/MultiSelect";
import { useVocabOptions } from "./onboarding/hooks";
import type { InterestProfile, Profile } from "../lib/types";
import { InterestFields, useVocab, type InterestDraft } from "./onboarding/InterestFields";
import { TargetUniversities, type Targets } from "./onboarding/TargetUniversities";

const STEPS = ["About you", "Interests", "Target universities"] as const;

/** A degree hint picks the next level as a default opportunity type. */
export function suggestTypes(degree: string): string[] {
  const d = degree.toLowerCase();
  if (/\b(phd|doctorate|doctoral)\b/.test(d)) return ["postdoc"];
  if (/\b(msc|ma|mphil|master|masters|meng)\b/.test(d)) return ["phd"];
  if (/\b(bsc|ba|beng|bachelor|bachelors|undergraduate)\b/.test(d)) return ["masters"];
  return [];
}

export function Onboarding({ onDone }: { onDone: (ip: InterestProfile | null) => void }) {
  const vocab = useVocab();
  const vo = useVocabOptions();
  const [step, setStep] = useState(0);
  const [nationalities, setNationalities] = useState<string[]>([]);
  const [degree, setDegree] = useState("");
  const [draft, setDraft] = useState<InterestDraft>({
    types: [], fields: [], topics: [], countries: [], fundingTypes: ["full", "partial"], tiers: [], freeOnly: false,
  });
  const [typesTouched, setTypesTouched] = useState(false);
  const [targets, setTargets] = useState<Targets | null>(null);
  const [targetsError, setTargetsError] = useState<Error | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [finished, setFinished] = useState<InterestProfile | null | undefined>(undefined);

  useEffect(() => {
    apiJson<Profile>("/profile")
      .then((p) => {
        setNationalities((n) => (n.length ? n : (p.nationalities ?? (p.nationality ? [p.nationality] : []))));
        setDegree((d) => d || p.degree || "");
      })
      .catch(() => undefined);
  }, []);

  function loadTargets() {
    setTargetsError(null);
    apiJson<Targets>(previewPath(vocab, draft.countries, draft.fields, draft.topics, 12))
      .then((t) => {
        setTargets(t);
        setSelected(t.ids.map(String));
      })
      .catch((e: unknown) => setTargetsError(e instanceof Error ? e : new Error(String(e))));
  }

  function next() {
    if (step === 0 && !typesTouched) setDraft((d) => ({ ...d, types: suggestTypes(degree) }));
    if (step === 1) loadTargets();
    setStep(step + 1);
  }

  async function finish() {
    setBusy(true);
    setError(null);
    try {
      const changed = targets && (selected.length !== targets.ids.length || selected.some((x, i) => x !== String(targets.ids[i])));
      const ip = await saveOnboarding({
        opportunityTypes: draft.types,
        fields: draft.fields,
        topics: draft.topics,
        countries: draft.countries,
        fundingTypes: draft.fundingTypes,
        tiers: draft.tiers,
        freeOnly: draft.freeOnly,
        nationalities,
        degree,
        targetIds: changed ? selected.map(Number) : null,
      });
      await startDiscovery();
      setFinished(ip);
    } catch (err) {
      setError(err instanceof Error ? err : new Error(String(err)));
    } finally {
      setBusy(false);
    }
  }

  async function skipAll() {
    setBusy(true);
    try {
      await markOnboardingDone();
      onDone(null);
    } catch (err) {
      setError(err instanceof Error ? err : new Error(String(err)));
      setBusy(false);
    }
  }

  if (finished !== undefined) {
    return (
      <main className="mx-auto max-w-2xl p-6">
        <Card className="border-line">
          <CardHeader>
            <CardTitle className="text-2xl">You are all set</CardTitle>
            <CardDescription className="text-muted" role="status">
              We are collecting opportunities for you. New ones will appear in your feed over the next few minutes.
            </CardDescription>
          </CardHeader>
          <CardFooter>
            <Button onClick={() => onDone(finished)}>Open MrScholar</Button>
          </CardFooter>
        </Card>
      </main>
    );
  }

  const last = step === STEPS.length - 1;
  return (
    <main className="mx-auto max-w-2xl p-6">
      <h1 className="text-3xl font-semibold">Welcome to MrScholar</h1>
      <p className="mt-2 mb-4 text-muted">A minute of setup gives you a feed that fits. Everything is optional and you can change it later in Profile.</p>
      <Card className="border-line">
        <CardHeader>
          <p className="text-sm text-muted">Step {step + 1} of {STEPS.length}</p>
          <Progress value={((step + 1) / STEPS.length) * 100} aria-label="Setup progress" />
          <CardTitle className="mt-2 text-xl">{STEPS[step]}</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {step === 0 && (
            <>
              <SearchSelect label="Current degree" options={stringOptions(vo?.degree_levels)} value={degree} onChange={setDegree} allowCustom placeholder="For example: BSc Computer Science" />
              <MultiSelect label="Nationalities" options={nationalityOptions(vocab)} value={nationalities} onChange={setNationalities} allowCustom placeholder="Search countries..." />
            </>
          )}
          {step === 1 && (
            <InterestFields
              preview
              vocab={vocab}
              value={draft}
              onChange={(v) => {
                if (v.types !== draft.types) setTypesTouched(true);
                setDraft(v);
              }}
            />
          )}
          {step === 2 && (
            <>
              {!targets && !targetsError && <p className="text-sm text-muted" role="status">Finding universities for you...</p>}
              {targetsError && <ErrorBox error={targetsError} onRetry={loadTargets} />}
              {targets && <TargetUniversities targets={targets} selected={selected} onChange={setSelected} />}
            </>
          )}
          {error && <ErrorBox error={error} />}
        </CardContent>
        <CardFooter className="flex flex-wrap justify-between gap-2">
          <div className="flex gap-2">
            {step > 0 && <Button variant="outline" disabled={busy} onClick={() => setStep(step - 1)}>Back</Button>}
            <Button variant="ghost" disabled={busy} onClick={() => void skipAll()}>Skip setup</Button>
          </div>
          <div className="flex gap-2">
            {step > 0 && !last && <Button variant="outline" disabled={busy} onClick={next}>Skip</Button>}
            {last ? (
              <Button disabled={busy} onClick={() => void finish()}>
                {busy && <Loader2 className="animate-spin" aria-hidden />}
                {busy ? "Saving..." : "Finish"}
              </Button>
            ) : (
              <Button onClick={next}>Next</Button>
            )}
          </div>
        </CardFooter>
      </Card>
    </main>
  );
}
