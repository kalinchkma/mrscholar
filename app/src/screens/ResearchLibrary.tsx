import { useState } from "react";
import { apiFetch, apiJson } from "../lib/api";
import { splitList } from "../lib/format";
import { jsonInit, useApiQuery } from "../lib/hooks";
import type { Page } from "../lib/types";
import { researchErrorMessage, type Analysis, type CollectionInfo, type Counted, type LibraryEntry } from "../lib/research";
import * as T from "@/components/ui/table";
import { Trash2 } from "lucide-react";
import { SearchSelect } from "@/components/SearchSelect";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Badge, Button, Card, Empty, ErrorBox, Loading, TextField } from "../components/ui";
import { InlineError, TextAreaField } from "./parts";
import type { WorkExt } from "../lib/types-research";
import { AuthorList } from "./ResearchWork";
import { PdfControl } from "./research/PdfControl";

function Table({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  if (!rows.length) return null;
  return (
    <Card className="p-0">
      <T.Table>
        <T.TableCaption className="mt-0 border-b border-line px-3 py-2 text-left text-base font-semibold text-fg caption-top">{caption}</T.TableCaption>
        <T.TableHeader>
          <T.TableRow>{head.map((h) => <T.TableHead key={h} scope="col">{h}</T.TableHead>)}</T.TableRow>
        </T.TableHeader>
        <T.TableBody>
          {rows.map((r, i) => (
            <T.TableRow key={i}>{r.map((c, j) => <T.TableCell key={j} className="break-words whitespace-normal">{c}</T.TableCell>)}</T.TableRow>
          ))}
        </T.TableBody>
      </T.Table>
    </Card>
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
      <p className="text-sm font-medium text-muted lg:col-span-2">{d.paper_count} paper{d.paper_count === 1 ? "" : "s"} in this collection.</p>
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
    <li className="list-none">
     <Card>
      <h3 className="font-semibold break-words">{e.paper.title}</h3>
      <AuthorList authors={e.paper.authors} onProfessor={onProfessor} />
      <p className="text-xs text-muted">{[e.paper.year, e.paper.venue].filter(Boolean).join(", ")}</p>
      {e.tags.length > 0 && <p className="mt-1 flex flex-wrap gap-1">{e.tags.map((t) => <Badge key={t}>{t}</Badge>)}</p>}
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <TextField label="Tags" value={tags} onChange={setTags} hint="Separate with commas" />
        <TextAreaField id={`notes-${e.paper_id}`} label="Notes" rows={2} value={notes} onChange={setNotes} />
      </div>
      <PdfControl paperId={e.paper_id} hasPdf={Boolean((e.paper as WorkExt).has_pdf)} size={(e.paper as WorkExt).pdf_size} onChanged={onChanged} />
      <div className="mt-3 flex flex-wrap gap-2">
        <Button disabled={!dirty} onClick={() => void save()}>Save changes</Button>
        <ConfirmDialog
          trigger={<Button variant="danger"><Trash2 aria-hidden="true" />Remove from collection</Button>}
          title="Remove from collection?"
          description={`"${e.paper.title}" will be removed from this collection, with its tags and notes.`}
          confirmLabel="Remove"
          onConfirm={() => void remove()}
        />
      </div>
     </Card>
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
      {error && <InlineError>{error}</InlineError>}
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
        <form aria-label="New collection" className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); if (name.trim()) void create(); }}>
          <div className="min-w-48 flex-1"><TextField label="New collection" value={name} onChange={setName} placeholder="For example: Thesis reading" /></div>
          <Button type="submit" disabled={!name.trim()}>Create</Button>
        </form>
        {createError && <div className="mt-3"><InlineError>{createError}</InlineError></div>}
      </Card>
      {loading ? <Loading what="Loading collections" /> : error ? <ErrorBox error={error} onRetry={reload} /> : !collections.length ? (
        <Empty>No collections yet. Create one above, then save papers from Search.</Empty>
      ) : (
        <>
          <div className="max-w-sm">
            <SearchSelect label="Collection" value={cid} onChange={setPicked} required placeholder="Choose a collection" options={collections.map((c) => ({ value: String(c.id), label: `${c.name} (${c.paper_count})` }))} />
          </div>
          <section aria-label="Papers"><h2 className="mb-3 text-base font-semibold">Papers</h2><Papers key={`${cid}-${collections.find((c) => String(c.id) === cid)?.paper_count}`} cid={Number(cid)} onProfessor={onProfessor} /></section>
          <section aria-label="Analysis"><h2 className="mb-3 text-base font-semibold">Analysis</h2><AnalysisView key={`a-${cid}-${collections.find((c) => String(c.id) === cid)?.paper_count}`} cid={Number(cid)} /></section>
        </>
      )}
    </div>
  );
}
