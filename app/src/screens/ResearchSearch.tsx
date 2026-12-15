import { useEffect, useState } from "react";
import { apiJson } from "../lib/api";
import { jsonInit, useApiQuery } from "../lib/hooks";
import { sourceNotes, sourceOptions, unavailableSources, withSource, type SearchPreset, type SearchState } from "../lib/researchExtras";
import type { SourceChoice, SourceList, WorkPageExt } from "../lib/types-research";
import {
  buildSearchBody, buildSimilarBody, EMPTY_SEARCH, researchErrorMessage, searchFormError, similarFormError,
  type CollectionInfo, type SearchForm, type SimilarOut,
} from "../lib/research";
import { Button, Card, CheckField, Empty, Loading, Pager, SelectField, TextField } from "../components/ui";
import { MultiSelect } from "@/components/MultiSelect";
import { fieldIdOptions } from "../lib/peopleOptions";
import { useVocabData } from "./professors/useChoices";
import { WorkCard } from "./ResearchWork";
import { SavedSearches } from "./research/SavedSearches";
import { InlineError, TextAreaField } from "./parts";

interface Shared {
  collections: CollectionInfo[];
  onProfessor: (id: number) => void;
  onSaved: () => void;
}
const LIMIT = 25;

interface SearchRequest {
  st: SearchState;
  page: number;
}
interface SearchOutcome {
  req: SearchRequest;
  result?: WorkPageExt;
  error?: string;
}

export function SearchTab({ collections, onProfessor, onSaved, initialAuthor = "", preset }: Shared & { initialAuthor?: string; preset?: SearchPreset }) {
  const sources = useApiQuery<SourceList>("/papers/search/sources");
  const vocab = useVocabData();
  const [source, setSource] = useState<SourceChoice>("all");
  const [author, setAuthor] = useState(initialAuthor);
  const [form, setForm] = useState<SearchForm>(preset ? { ...EMPTY_SEARCH, q: preset.q, field_ids: preset.field_ids } : EMPTY_SEARCH);
  // The search that is wanted (set by Search, the pager, a chip or a preset) and what came back for it.
  const [req, setReq] = useState<SearchRequest | null>(preset ? { st: { form: { ...EMPTY_SEARCH, q: preset.q, field_ids: preset.field_ids }, author: "", source: "all" }, page: 1 } : null);
  const [out, setOut] = useState<SearchOutcome | null>(null);
  const [formError, setFormError] = useState("");
  const set = <K extends keyof SearchForm>(k: K, v: SearchForm[K]) => setForm({ ...form, [k]: v });
  const current: SearchState = { form, author, source };

  useEffect(() => {
    if (!req) return;
    let cancelled = false;
    apiJson<WorkPageExt>("/papers/search", jsonInit("POST", withSource(buildSearchBody(req.st.form, req.page, LIMIT), req.st.source, req.st.author)))
      .then((result) => !cancelled && setOut({ req, result }))
      .catch((e: unknown) => !cancelled && setOut({ req, error: researchErrorMessage(e) }));
    return () => {
      cancelled = true;
    };
  }, [req]);

  const busy = req !== null && out?.req !== req;
  const error = formError || (out?.req === req ? (out?.error ?? "") : "");
  const result = out?.result;
  const lastPage = out?.req.page ?? 1;

  function problemWith(st: SearchState): string {
    const a = st.author.trim();
    const problem = st.form.q.trim() && a ? searchFormError(st.form) : a ? searchFormError({ ...st.form, q: "x" }) : searchFormError(st.form);
    return problem ?? (a && a.length < 2 ? "The author name needs at least two letters." : "");
  }
  function start(st: SearchState, page: number) {
    const problem = problemWith(st);
    setFormError(problem);
    if (!problem) setReq({ st, page });
  }
  function runSaved(st: SearchState) {
    setForm(st.form);
    setAuthor(st.author);
    setSource(st.source);
    start(st, 1);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form role="search" aria-label="Search papers" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(e) => { e.preventDefault(); if (!busy) start(current, 1); }}>
          <div className="sm:col-span-2">
            <TextField label="Topic, title or DOI" value={form.q} onChange={(v) => set("q", v)} />
          </div>
          <TextField label="Author (optional)" value={author} onChange={setAuthor} />
          <div>
            <SelectField label="Source" value={source} onChange={(v) => setSource(v as SourceChoice)} any={null} options={sourceOptions(sources.data?.items)} />
            {unavailableSources(sources.data?.items).length > 0 && <p className="mt-1 text-xs text-muted">{unavailableSources(sources.data?.items).join(", ")} needs an API key and is off.</p>}
          </div>
          <div className="sm:col-span-2">
            <MultiSelect label="Fields of study" options={fieldIdOptions(vocab)} value={form.field_ids} onChange={(v) => set("field_ids", v)} max={50} placeholder="Any field" />
          </div>
          <TextField label="Year from" type="number" value={form.year_from} onChange={(v) => set("year_from", v)} />
          <TextField label="Year to" type="number" value={form.year_to} onChange={(v) => set("year_to", v)} />
          <TextField label="Minimum citations" type="number" value={form.min_citations} onChange={(v) => set("min_citations", v)} />
          <SelectField label="Sort by" value={form.sort} onChange={(v) => set("sort", v)} any={null} options={[{ value: "relevance", label: "Relevance" }, { value: "citations", label: "Most cited" }, { value: "newest", label: "Newest" }]} />
          <CheckField label="Open access only" checked={form.open_access} onChange={(v) => set("open_access", v)} />
          <div className="flex flex-wrap items-center gap-2 sm:col-span-2 lg:col-span-4">
            <Button type="submit" variant="primary" disabled={busy}>{busy ? "Searching..." : "Search"}</Button>
          </div>
        </form>
        <div className="mt-3 border-t border-line pt-3">
          <SavedSearches current={current} canSave={!problemWith(current)} onRun={runSaved} />
        </div>
      </Card>
      <div aria-live="polite">
        {busy && <Loading what="Searching papers" />}
        {error && <InlineError>{error}</InlineError>}
        {!busy && result && (result.items.length === 0 ? (
          <><Empty>No papers matched. Try fewer filters or different words.</Empty>
          {sourceNotes(result.source_status).length > 0 && <ul aria-label="Source notes" className="mt-2 list-disc pl-5 text-sm text-warn">{sourceNotes(result.source_status).map((n) => <li key={n}>{n}</li>)}</ul>}</>
        ) : (
          <>
            <p className="mb-3 text-sm font-medium text-muted">{result.total.toLocaleString()} result{result.total === 1 ? "" : "s"}</p>
            {sourceNotes(result.source_status).length > 0 && (
              <ul aria-label="Source notes" className="mb-2 list-disc pl-5 text-sm text-warn">{sourceNotes(result.source_status).map((n) => <li key={n}>{n}</li>)}</ul>
            )}
            <ul aria-label="Search results" className="grid gap-3">
              {result.items.map((w, i) => <WorkCard key={w.openalex_id ?? w.doi ?? i} work={w} collections={collections} onProfessor={onProfessor} onSaved={onSaved} />)}
            </ul>
            <Pager total={result.total} limit={LIMIT} offset={(lastPage - 1) * LIMIT} onChange={(o) => out && start(out.req.st, o / LIMIT + 1)} />
          </>
        ))}
        {!busy && !result && !error && <Empty>Search for a topic, a title or paste a DOI.</Empty>}
      </div>
    </div>
  );
}

export function SimilarTab({ collections, onProfessor, onSaved }: Shared) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<SimilarOut>();

  async function run() {
    const problem = similarFormError(text);
    if (problem) return setError(problem);
    setBusy(true);
    setError("");
    try {
      setResult(await apiJson<SimilarOut>("/papers/similar", jsonInit("POST", buildSimilarBody(text))));
    } catch (e) {
      setError(researchErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form aria-label="Find similar papers" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (!busy) void run(); }}>
          <TextAreaField id="seed-dois" label="Seed DOIs (up to 5, one per line)" rows={4} value={text} onChange={setText} placeholder="10.1000/example" />
          <div><Button type="submit" variant="primary" disabled={busy}>{busy ? "Looking..." : "Find similar papers"}</Button></div>
        </form>
      </Card>
      <div aria-live="polite">
        {busy && <Loading what="Looking for related papers" />}
        {error && <InlineError>{error}</InlineError>}
        {!busy && result && (
          <>
            <h2 className="mb-1 text-base font-semibold">Seeds</h2>
            <ul aria-label="Seed papers" className="mb-4 list-disc pl-5 text-sm">
              {result.seeds.map((s, i) => <li key={i} className="break-words">{s.title}{s.year ? ` (${s.year})` : ""}</li>)}
            </ul>
            <h2 className="mb-2 text-base font-semibold">Related papers, best first</h2>
            {result.items.length === 0 ? <Empty>No related papers found.</Empty> : (
              <ol aria-label="Related papers" className="grid gap-3">
                {result.items.map((w, i) => <WorkCard key={w.openalex_id ?? w.doi ?? i} work={w} collections={collections} onProfessor={onProfessor} onSaved={onSaved} />)}
              </ol>
            )}
          </>
        )}
      </div>
    </div>
  );
}
