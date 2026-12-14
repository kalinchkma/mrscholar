import { useState } from "react";
import { markOnboardingDone, saveOnboarding } from "../lib/onboarding";
import { splitList } from "../lib/format";
import { FIELD_SUGGESTIONS, FUNDING_NEED_OPTIONS, TYPE_OPTIONS } from "../lib/options";
import type { InterestProfile } from "../lib/types";
import { Button, Card, CheckField, CheckGroup, ErrorBox, SelectField, TextField } from "../components/ui";

export function Onboarding({ onDone }: { onDone: (ip: InterestProfile | null) => void }) {
  const [types, setTypes] = useState<string[]>([]);
  const [fields, setFields] = useState("");
  const [topics, setTopics] = useState("");
  const [countries, setCountries] = useState("");
  const [fundingNeed, setFundingNeed] = useState("partial_ok");
  const [freeOnly, setFreeOnly] = useState(false);
  const [nationality, setNationality] = useState("");
  const [degree, setDegree] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const ip = await saveOnboarding({
        opportunityTypes: types,
        fields: splitList(fields),
        topics: splitList(topics),
        countries: splitList(countries),
        fundingNeed: fundingNeed as "full_only" | "partial_ok" | "self_funded_ok",
        freeOnly,
        nationality,
        degree,
      });
      onDone(ip);
    } catch (err) {
      setError(err instanceof Error ? err : new Error(String(err)));
      setBusy(false);
    }
  }

  async function skip() {
    setBusy(true);
    try {
      await markOnboardingDone();
      onDone(null);
    } catch (err) {
      setError(err instanceof Error ? err : new Error(String(err)));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-2xl p-6">
      <h1 className="text-3xl font-semibold">Welcome to MrScholar</h1>
      <p className="mt-2 text-muted">
        Tell us what you are looking for. We use your answers to choose the default filters on your feed. You can change them any time in Profile.
      </p>
      <form onSubmit={submit} className="mt-6 flex flex-col gap-5">
        <Card className="flex flex-col gap-4">
          <CheckGroup legend="What are you looking for?" options={TYPE_OPTIONS} value={types} onChange={setTypes} />
          <TextField label="Field of study" value={fields} onChange={setFields} hint={`Separate several with commas. For example: ${FIELD_SUGGESTIONS.slice(0, 3).join(", ")}`} />
          <TextField label="Topics you care about" value={topics} onChange={setTopics} hint="For example: machine learning, surgery, control systems" />
          <TextField label="Countries you would study in" value={countries} onChange={setCountries} hint="Separate with commas. The first one is used as the default filter." />
        </Card>
        <Card className="flex flex-col gap-4">
          <SelectField label="Funding" value={fundingNeed} onChange={setFundingNeed} options={FUNDING_NEED_OPTIONS} any={null} />
          <CheckField label="Show only options that are free to apply (no fee, or fee waiver)" checked={freeOnly} onChange={setFreeOnly} />
        </Card>
        <Card className="flex flex-col gap-4">
          <TextField label="Nationality (optional)" value={nationality} onChange={setNationality} />
          <TextField label="Current degree (optional)" value={degree} onChange={setDegree} placeholder="For example: BSc Computer Science" />
        </Card>
        {error && <ErrorBox error={error} />}
        <div className="flex gap-3">
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Saving..." : "Save and continue"}
          </Button>
          <Button onClick={() => void skip()} disabled={busy}>
            Skip for now
          </Button>
        </div>
      </form>
    </main>
  );
}
