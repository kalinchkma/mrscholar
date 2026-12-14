import { apiJson } from "./api";
import { label } from "./format";
import type { MsOption } from "./multiselect";
import type { FundingNeed } from "./types";

export interface Vocab {
  fields: { id: number; name: string; subfields: { id: number; name: string }[] }[];
  countries: { code: string; name: string }[];
  funding_types: string[];
  opportunity_types: string[];
}

let cached: Promise<Vocab> | null = null;

/** GET /vocab once per session. A failed load is not cached, so the next call retries. */
export function loadVocab(): Promise<Vocab> {
  if (!cached) {
    cached = apiJson<Vocab>("/vocab").catch((e: unknown) => {
      cached = null;
      throw e;
    });
  }
  return cached;
}

export function resetVocabCache(): void {
  cached = null;
}

export const fieldOptions = (v: Vocab): MsOption[] => v.fields.map((f) => ({ value: f.name, label: f.name }));

/** Subfields grouped under their field name; duplicate subfield names are listed once. */
export function topicOptions(v: Vocab): MsOption[] {
  const seen = new Set<string>();
  const out: MsOption[] = [];
  for (const f of v.fields) {
    for (const s of f.subfields) {
      if (seen.has(s.name)) continue;
      seen.add(s.name);
      out.push({ value: s.name, label: s.name, group: f.name });
    }
  }
  return out;
}

/** Countries sorted by name; the value is the ISO code (what opportunities store). */
export const countryOptions = (v: Vocab): MsOption[] =>
  [...v.countries].sort((a, b) => a.name.localeCompare(b.name)).map((c) => ({ value: c.code, label: c.name }));

export const plainOptions = (xs: string[]): MsOption[] => xs.map((value) => ({ value, label: label(value) }));

/** The interest profile stores one funding need; the picker offers funding types. Pick the most permissive. */
export function fundingNeedFromTypes(types: string[]): FundingNeed {
  if (types.includes("self_funded")) return "self_funded_ok";
  if (types.some((t) => t !== "full")) return "partial_ok";
  return types.length > 0 ? "full_only" : "partial_ok";
}

export function typesFromFundingNeed(need: FundingNeed | undefined): string[] {
  if (need === "full_only") return ["full"];
  if (need === "self_funded_ok") return ["full", "partial", "self_funded"];
  return ["full", "partial"];
}
