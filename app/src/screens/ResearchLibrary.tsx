import { useState } from "react";
import { apiFetch, apiJson } from "../lib/api";
import { splitList } from "../lib/format";
import { jsonInit, useApiQuery } from "../lib/hooks";
import type { Page } from "../lib/types";
import { researchErrorMessage, type Analysis, type CollectionInfo, type Counted, type LibraryEntry } from "../lib/research";
import { Badge, Button, Card, Empty, ErrorBox, Loading, SelectField, TextField } from "../components/ui";
import { AuthorList } from "./ResearchWork";

function Table({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  if (!rows.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="pb-1 text-left font-semibold">{caption}</caption>
        <thead>
          <tr>{head.map((h) => <th key={h} scope="col" className="border-b border-line px-2 py-1 font-medium text-muted">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{r.map((c, j) => <td key={j} className="border-b border-line/50 px-2 py-1 break-words">{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
const counted = (xs: Counted[]) => xs.map((x) => [x.name, x.papers]);

function AnalysisView({ cid }: { cid: number }) {
  const a = useApiQuery<Analysis>(`/library/collections/${cid}/analysis`);
  if (a.loading) return <Loading what="Analysing" />;
  if (a.error) return <ErrorBox error={a.error} onRetry={a.reload} />;
  const d = a.data;
  if (!d || d.paper_count === 0) return <Empty>Save some papers to see an analysis.</Empty>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <p className="lg:col-span-2 text-sm">{d.paper_count} paper{d.paper_count === 1 ? "" : "s"} in this collection.</p>
      <Table caption="Papers per year" head={["Year", "Papers"]} rows={d.timeline.map((t) => [t.year, t.papers])} />
      <Table caption="Top authors" head={["Author", "Papers"]} rows={counted(d.top_authors)} />
      <Table caption="Top venues" head={["Venue", "Papers"]} rows={counted(d.top_venues)} />
      <Table caption="Top institutions" head={["Institution", "Papers"]} rows={counted(d.top_institutions)} />
      <Table caption="Keywords" head={["Keyword", "Papers"]} rows={counted(d.keywords)} />
      <Table caption="Most cited" head={["Title", "Year", "Citations"]} rows={d.most_cited.map((p) => [p.title, p.year ?? "-", p.citations ?? "-"])} />
    </div>
  );
}

function EntryCard({ e, onProfessor, onChanged, onError }: { e: LibraryEntry; onProfessor: (id: number) => void; onChanged: () => void; onError: (m: string) => void }) {
  const [tags, setTags] = useState(e.tags.join(", "));
  const [notes, setNotes] = useState(e.notes ?? "");
  const dirty = tags !== e.tags.join(", ") || notes !== (e.notes ?? "");
  const base = `/library/collections/${e.collection_id}/papers/${e.paper_id}`;
  async function save() {
    try {
      await apiJson<LibraryEntry>(base, jsonInit("PATCH", { tags: splitList(tags), notes }));
      onChanged();
    } catch (x) {
      onError(researchErrorMessage(x));
    }
  }
  async function remove() {
    const res = await apiFetch(base, { method: "DELETE" });
    if (res.ok) onChanged();
    else onError(`Remove failed: HTTP ${res.status}`);
  }
  return (
    <li className="rounded-lg border border-line bg-surface p-3">
      <h3 className="font-semibold break-words">{e.paper.title}</h3>
      <AuthorList authors={e.paper.authors} onProfessor={onProfessor} />
      <p className="text-xs text-muted">{[e.paper.year, e.paper.venue].filter(Boolean).join(", ")}</p>
      {e.tags.length > 0 && <p className="mt-1 flex flex-wrap gap-1">{e.tags.map((t) => <Badge key={t}>{t}</Badge>)}</p>}
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <TextField label="Tags" value={tags} onChange={setTags} hint="Separate with commas" />
        <div className="flex flex-col gap-1">
          <label htmlFor={`notes-${e.paper_id}`} className="text-sm font-medium">Notes</label>
          <textarea id={`notes-${e.paper_id}`} rows={2} className="w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-fg" value={notes} onChange={(x) => setNotes(x.target.value)} />
        </div>
      </div>
      <div className="mt-2 flex gap-2">
        <Button disabled={!dirty} onClick={() => void save()}>Save changes</Button>
        <Button variant="danger" onClick={() => void remove()}>Remove from collection</Button>
      </div>
    </li>
  );
}

function Papers({ cid, onProfessor }: { cid: number; onProfessor: (id: number) => void }) {
  const [tag, setTag] = useState("");
  const [error, setError] = useState("");
  const qs = new URLSearchParams({ limit: "100" });
  if (tag.trim()) qs.set("tag", tag.trim());
  const list = useApiQuery<Page<LibraryEntry>>(`/library/collections/${cid}/papers?${qs.toString()}`);
  return (
    <div className="flex flex-col gap-3">
      <TextField label="Filter by tag" value={tag} onChange={setTag} hint="Exact tag name" />
      {error && <p role="alert" className="text-danger">{error}</p>}
      {list.loading ? <Loading what="Loading papers" /> : list.error ? <ErrorBox error={list.error} onRetry={list.reload} /> : !list.data?.items.length ? (
        <Empty>{tag.trim() ? "No papers with that tag." : "No papers in this collection yet. Find some in Search."}</Empty>
      ) : (
        <ul aria-label="Papers in collection" className="grid gap-3">
          {list.data.items.map((e) => <EntryCard key={`${e.paper_id}-${e.added_at}`} e={e} onProfessor={onProfessor} onChanged={() => { setError(""); list.reload(); }} onError={setError} />)}
        </ul>
      )}
    </div>
  );
}

export function LibraryTab({ collections, loading, error, reload, onProfessor }: {
  collections: CollectionInfo[];
  loading: boolean;
  error: Error | undefined;
  reload: () => void;
  onProfessor: (id: number) => void;
}) {
  const [picked, setPicked] = useState("");
  const [name, setName] = useState("");
  const [createError, setCreateError] = useState("");
  const cid = picked && collections.some((c) => String(c.id) === picked) ? picked : collections[0] ? String(collections[0].id) : "";

  async function create() {
    setCreateError("");
    try {
      const c = await apiJson<{ id: number }>("/library/collections", jsonInit("POST", { name: name.trim() }));
      setName("");
      setPicked(String(c.id));
      reload();
    } catch (e) {
      setCreateError(researchErrorMessage(e));
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form aria-label="New collection" className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) void create(); }}>
          <div className="min-w-48 flex-1"><TextField label="New collection" value={name} onChange={setName} placeholder="For example: Thesis reading" /></div>
          <Button type="submit" disabled={!name.trim()}>Create</Button>
        </form>
        {createError && <p role="alert" className="mt-2 text-danger">{createError}</p>}
      </Card>
      {loading ? <Loading what="Loading collections" /> : error ? <ErrorBox error={error} onRetry={reload} /> : !collections.length ? (
        <Empty>No collections yet. Create one above, then save papers from Search.</Empty>
      ) : (
        <>
          <div className="max-w-sm">
            <SelectField label="Collection" value={cid} onChange={setPicked} any={null} options={collections.map((c) => ({ value: String(c.id), label: `${c.name} (${c.paper_count})` }))} />
          </div>
          <section aria-label="Papers"><h2 className="mb-2 text-lg font-semibold">Papers</h2><Papers key={`${cid}-${collections.find((c) => String(c.id) === cid)?.paper_count}`} cid={Number(cid)} onProfessor={onProfessor} /></section>
          <section aria-label="Analysis"><h2 className="mb-2 text-lg font-semibold">Analysis</h2><AnalysisView key={`a-${cid}-${collections.find((c) => String(c.id) === cid)?.paper_count}`} cid={Number(cid)} /></section>
        </>
      )}
    </div>
  );
}
