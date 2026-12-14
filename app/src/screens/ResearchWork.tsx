import { useState } from "react";
import { apiJson } from "../lib/api";
import { jsonInit } from "../lib/hooks";
import { buildSaveBody, researchErrorMessage, type CollectionInfo, type LibraryEntry, type Work } from "../lib/research";
import { SafeLink } from "../components/SafeLink";
import { Badge, Button, SelectField, TextField } from "../components/ui";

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
    <div className="mt-2 grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]">
      <SelectField label="Collection" value={chosen} onChange={setCid} any={null} options={collections.map((c) => ({ value: String(c.id), label: c.name }))} />
      <TextField label="Tags" value={tags} onChange={setTags} hint="Separate with commas" />
      <Button disabled={busy} onClick={() => void save()}>{busy ? "Saving..." : "Save to library"}</Button>
      {msg && <p role={msg.ok ? "status" : "alert"} className={`text-sm sm:col-span-3 ${msg.ok ? "text-success" : "text-danger"}`}>{msg.text}</p>}
    </div>
  );
}

/** One paper from search or similar. All text is rendered as text. */
export function WorkCard({ work, collections, onProfessor, onSaved }: {
  work: Work;
  collections: CollectionInfo[];
  onProfessor: (id: number) => void;
  onSaved: () => void;
}) {
  return (
    <li className="rounded-lg border border-line bg-surface p-3">
      <h3 className="font-semibold break-words">{work.title}</h3>
      <AuthorList authors={work.authors} onProfessor={onProfessor} />
      <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
        {work.year != null && <span>{work.year}</span>}
        {work.venue && <span className="break-words">{work.venue}</span>}
        <span>{work.citations != null ? `${work.citations.toLocaleString()} citations` : "citations unknown"}</span>
        {work.library_paper_id != null && <Badge tone="good">In your library</Badge>}
      </p>
      {work.reasons && work.reasons.length > 0 && (
        <ul aria-label="Why this paper" className="mt-1 list-disc pl-5 text-sm">
          {work.reasons.map((r, i) => <li key={i} className="break-words">{r}</li>)}
        </ul>
      )}
      {work.abstract && (
        <details className="mt-1">
          <summary className="cursor-pointer text-sm text-accent">Abstract</summary>
          <p className="mt-1 text-sm break-words whitespace-pre-line">{work.abstract}</p>
        </details>
      )}
      <p className="mt-1 flex flex-wrap gap-x-4 text-sm">
        {work.doi && <SafeLink href={`https://doi.org/${work.doi}`}>DOI {work.doi}</SafeLink>}
        {work.oa_url && <SafeLink href={work.oa_url}>Free full text</SafeLink>}
      </p>
      <SaveControl work={work} collections={collections} onSaved={onSaved} />
    </li>
  );
}
