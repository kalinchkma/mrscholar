import { useEffect, useState } from "react";
import { MultiSelect } from "@/components/MultiSelect";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { countryOptions, fieldOptions, loadVocab, plainOptions, topicOptions, type Vocab } from "@/lib/vocab";

export interface InterestDraft {
  types: string[];
  fields: string[];
  topics: string[];
  countries: string[];
  fundingTypes: string[];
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
export function InterestFields({ value, onChange, vocab }: { value: InterestDraft; onChange: (v: InterestDraft) => void; vocab: Vocab | null }) {
  const set = <K extends keyof InterestDraft>(k: K, v: InterestDraft[K]) => onChange({ ...value, [k]: v });
  return (
    <div className="flex flex-col gap-4">
      <MultiSelect label="Fields of study" options={vocab ? fieldOptions(vocab) : []} value={value.fields} onChange={(v) => set("fields", v)} allowCustom placeholder="Search fields..." />
      <MultiSelect label="Topics" options={vocab ? topicOptions(vocab) : []} value={value.topics} onChange={(v) => set("topics", v)} allowCustom placeholder="Search topics..." />
      <MultiSelect label="Countries to study in" options={vocab ? countryOptions(vocab) : []} value={value.countries} onChange={(v) => set("countries", v)} placeholder="Search countries..." />
      <MultiSelect label="What you are looking for" options={plainOptions(vocab?.opportunity_types ?? [])} value={value.types} onChange={(v) => set("types", v)} placeholder="Any type" />
      <MultiSelect label="Funding you would accept" options={plainOptions(vocab?.funding_types ?? [])} value={value.fundingTypes} onChange={(v) => set("fundingTypes", v)} placeholder="Select funding types..." />
      <div className="flex items-center gap-2">
        <Checkbox id="free-only" checked={value.freeOnly} onCheckedChange={(c) => set("freeOnly", c === true)} />
        <Label htmlFor="free-only">Show only options that are free to apply (no fee, or fee waiver)</Label>
      </div>
    </div>
  );
}
