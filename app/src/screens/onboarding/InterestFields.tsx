import { useEffect, useState } from "react";
import { MultiSelect } from "@/components/MultiSelect";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { enumOptions } from "@/lib/choices";
import { countryOptions, fieldOptions, loadVocab, topicOptions, type Vocab } from "@/lib/vocab";
import { useVocabOptions } from "./hooks";
import { UniversityPreview } from "./UniversityPreview";

export interface InterestDraft {
  types: string[];
  fields: string[];
  topics: string[];
  countries: string[];
  fundingTypes: string[];
  tiers: string[];
  freeOnly: boolean;
}

/** The vocabulary, or null while loading or when it could not be loaded (pickers then accept custom values only). */
export function useVocab(): Vocab | null {
  const [vocab, setVocab] = useState<Vocab | null>(null);
  useEffect(() => {
    let live = true;
    loadVocab()
      .then((v) => live && setVocab(v))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return vocab;
}

/** The interest pickers shared by onboarding and the Profile screen. */
export function InterestFields({ value, onChange, vocab, preview = false }: { value: InterestDraft; onChange: (v: InterestDraft) => void; vocab: Vocab | null; preview?: boolean }) {
  const vo = useVocabOptions();
  // Prefer the enum lists from /vocab/options; fall back to /vocab when they could not be loaded.
  const types = enumOptions(vo?.opportunity_types ?? vocab?.opportunity_types);
  const funding = enumOptions(vo?.funding_types ?? vocab?.funding_types);
  const set = <K extends keyof InterestDraft>(k: K, v: InterestDraft[K]) => onChange({ ...value, [k]: v });
  return (
    <div className="flex flex-col gap-4">
      <MultiSelect label="Fields of study" options={vocab ? fieldOptions(vocab) : []} value={value.fields} onChange={(v) => set("fields", v)} allowCustom placeholder="Search fields..." />
      <MultiSelect label="Topics" options={vocab ? topicOptions(vocab) : []} value={value.topics} onChange={(v) => set("topics", v)} allowCustom placeholder="Search topics..." />
      <MultiSelect label="Countries to study in" options={vocab ? countryOptions(vocab) : []} value={value.countries} onChange={(v) => set("countries", v)} placeholder="Search countries..." />
      <MultiSelect label="What you are looking for" options={types} value={value.types} onChange={(v) => set("types", v)} placeholder="Any type" />
      <MultiSelect label="Funding you would accept" options={funding} value={value.fundingTypes} onChange={(v) => set("fundingTypes", v)} placeholder="Select funding types..." />
      <MultiSelect label="University tiers" options={enumOptions(vo?.tiers)} value={value.tiers} onChange={(v) => set("tiers", v)} allowCustom={!vo} placeholder="Any tier" />
      {preview && <UniversityPreview vocab={vocab} countries={value.countries} fields={value.fields} topics={value.topics} />}
      <div className="flex items-center gap-2">
        <Checkbox id="free-only" checked={value.freeOnly} onCheckedChange={(c) => set("freeOnly", c === true)} />
        <Label htmlFor="free-only">Show only options that are free to apply (no fee, or fee waiver)</Label>
      </div>
    </div>
  );
}
