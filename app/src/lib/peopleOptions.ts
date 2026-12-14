import { buildQuery, type UniversityHit } from "./choices";
import type { MsOption } from "./multiselect";
import type { Vocab } from "./vocab";

export interface ProfessorFilters {
  q: string;
  countries: string[];
  universityIds: string[];
  topics: string[];
  accepting: string[];
  positions: string[];
}

export const EMPTY_PROFESSOR_FILTERS: ProfessorFilters = { q: "", countries: [], universityIds: [], topics: [], accepting: [], positions: [] };

const MAX_PARAM = 50;
const clean = (xs: string[], keep: (x: string) => boolean = () => true): string[] =>
  [...new Set(xs.map((x) => x.trim()).filter((x) => x !== "" && keep(x)))].slice(0, MAX_PARAM);

/** Only two-letter ISO codes reach the server; free-text countries are dropped. */
export const cleanCountries = (xs: string[]): string[] => clean(xs.map((x) => x.toUpperCase()), (x) => /^[A-Z]{2}$/.test(x));

/** Only digit strings are valid field ids (custom field names are dropped). */
export const cleanFieldIds = (xs: string[], max = MAX_PARAM): string[] => clean(xs, (x) => /^[0-9]{1,5}$/.test(x)).slice(0, max);

/** Query string for GET /professors. */
export function professorQuery(f: ProfessorFilters, limit = 50): string {
  return buildQuery({
    limit,
    q: f.q.trim(),
    countries: cleanCountries(f.countries),
    university_ids: clean(f.universityIds, (x) => /^[0-9]+$/.test(x)),
    topics: clean(f.topics),
    accepting_statuses: clean(f.accepting),
    positions: clean(f.positions),
  });
}

/** Path for GET /universities/search; a blank query still lists the first universities. */
export const universitySearchPath = (q: string, limit = 30): string => `/universities/search${buildQuery({ q: q.trim().slice(0, 100), limit })}`;

export const universityLabel = (u: UniversityHit): string => (u.country ? `${u.name} (${u.country})` : u.name);

export const universityOptions = (hits: readonly UniversityHit[] | undefined): MsOption[] =>
  (hits ?? []).map((u) => ({ value: String(u.id), label: universityLabel(u) }));

/** Vocabulary fields as options keyed by OpenAlex field id (digits), for trends and paper search. */
export const fieldIdOptions = (v: Vocab | null | undefined): MsOption[] => (v?.fields ?? []).map((f) => ({ value: String(f.id), label: f.name }));

/** Body for POST /professors/discover. */
export function discoverBody(universityIds: string[], topics: string[]): { university_id: number; topics: string[] } | null {
  const id = Number(universityIds[0]);
  const t = clean(topics);
  return Number.isInteger(id) && id > 0 && t.length ? { university_id: id, topics: t } : null;
}

/** Body for PATCH /professors/{id} from the edit form. */
export function professorPatchBody(f: { email: string; labUrl: string; position: string[]; accepting: string[]; topics: string[] }): Record<string, unknown> {
  const body: Record<string, unknown> = {
    email: f.email.trim() || null,
    lab_url: f.labUrl.trim() || null,
    position: f.position[0]?.trim() || null,
    topics: clean(f.topics),
  };
  if (f.accepting[0]) body.accepting_status = f.accepting[0];
  return body;
}
