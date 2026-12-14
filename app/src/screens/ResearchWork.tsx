import { useState } from "react";
import { apiJson } from "../lib/api";
import { jsonInit } from "../lib/hooks";
import { buildSaveBody, researchErrorMessage, type CollectionInfo, type LibraryEntry, type Work } from "../lib/research";
import { sourceLabel } from "../lib/researchExtras";
import type { WorkExt } from "../lib/types-research";
import { SafeLink } from "../components/SafeLink";
import { BookOpen, Calendar, Quote } from "lucide-react";
import { SearchSelect } from "@/components/SearchSelect";
import { Badge, Button, Card, TextField } from "../components/ui";
import { InlineError, MetaItem } from "./parts";

export function AuthorList({ authors, onProfessor }: { authors: Work["authors"]; onProfessor: (id: number) => void }) {
  if (!authors.length) return <p className="text-sm text-muted">Authors unknown</p>;
  const shown = authors.slice(0, 12);
  return (
    <p className="text-sm break-words">
      {shown.map((a, i) => (
        <span key={`${a.name}-${i}`}>
          {i > 0 && ", "}
          {a.professor_id != null ? (
            <button type="button" className="text-accent underline underline-offset-2" title="Open professor profile" onClick={() => onProfessor(a.professor_id as number)}>
              {a.name}
            </button>
          ) : (
            a.name
          )}
        </span>
      ))}
      {authors.length > shown.length && <span className="text-muted"> and {authors.length - shown.length} more</span>}
    </p>
  );
}

function SaveControl({ work, collections, onSaved }: { work: Work; collections: CollectionInfo[]; onSaved: () => void }) {
  const [cid, setCid] = useState(collections[0] ? String(collections[0].id) : "");
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const body = buildSaveBody(work, tags);
  const chosen = cid || (collections[0] ? String(collections[0].id) : "");

  if (!collections.length) return <p className="mt-2 text-sm text-muted">Create a collection in the Library tab to save papers.</p>;
  if (!body) return null;

  async function save() {
    setBusy(true);
    setMsg(null);
    try {
      await apiJson<LibraryEntry>(`/library/collections/${chosen}/papers`, jsonInit("POST", body));
      setMsg({ ok: true, text: "Saved to your library." });
      onSaved();
    } catch (e) {
      setMsg({ ok: false, text: researchErrorMessage(e) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="mt-3 grid items-end gap-2 border-t border-line pt-3 sm:grid-cols-[1fr_1fr_auto]">
      <SearchSelect label="Collection" value={chosen} onChange={setCid} required placeholder="Choose a collection" options={collections.map((c) => ({ value: String(c.id), label: c.name }))} />
      <TextField label="Tags" value={tags} onChange={setTags} hint="Separate with commas" />
      <Button disabled={busy} onClick={() => void save()}>{busy ? "Saving..." : "Save to library"}</Button>
      {msg && (msg.ok ? <p role="status" className="text-sm text-success sm:col-span-3">{msg.text}</p> : <div className="sm:col-span-3"><InlineError>{msg.text}</InlineError></div>)}
    </div>
  );
}

/** One paper from search or similar. All text is rendered as text. */
export function WorkCard({ work, collections, onProfessor, onSaved }: {
  work: WorkExt;
  collections: CollectionInfo[];
  onProfessor: (id: number) => void;
  onSaved: () => void;
}) {
  return (
    <li className="list-none">
      <Card>
      <h3 className="font-semibold break-words">{work.title}</h3>
      <AuthorList authors={work.authors} onProfessor={onProfessor} />
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        {work.year != null && <MetaItem icon={Calendar}>{work.year}</MetaItem>}
        {work.venue && <MetaItem icon={BookOpen}>{work.venue}</MetaItem>}
        <MetaItem icon={Quote}>{work.citations != null ? `${work.citations.toLocaleString()} citations` : "citations unknown"}</MetaItem>
        {work.sources?.map((id) => <Badge key={id} tone="gold">{sourceLabel(id)}</Badge>)}
        {work.library_paper_id != null && <Badge tone="good">In your library</Badge>}
      </div>
      {work.reasons && work.reasons.length > 0 && (
        <ul aria-label="Why this paper" className="mt-2 list-disc pl-5 text-sm">
          {work.reasons.map((r, i) => <li key={i} className="break-words">{r}</li>)}
        </ul>
      )}
      {work.abstract && (
        <details className="mt-2">
          <summary className="cursor-pointer text-sm text-accent">Abstract</summary>
          <p className="mt-1 text-sm break-words whitespace-pre-line">{work.abstract}</p>
        </details>
      )}
      <p className="mt-2 flex flex-wrap gap-x-4 text-sm">
        {work.doi && <SafeLink href={`https://doi.org/${work.doi}`}>DOI {work.doi}</SafeLink>}
        {work.oa_url && <SafeLink href={work.oa_url}>Free full text</SafeLink>}
      </p>
      <SaveControl work={work} collections={collections} onSaved={onSaved} />
      </Card>
    </li>
  );
}
