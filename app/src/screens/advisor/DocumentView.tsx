import { useState } from "react";
import { ChevronDown, Copy, Download, Pencil, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Textarea } from "@/components/ui/textarea";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Markdown } from "../../components/Markdown";
import { Card } from "../../components/ui";
import { deleteDocument, exportDocument, MAX_DOC_BODY, updateDocument, type AdvisorDocument, type ExportFormat } from "../../lib/advisor";
import { revealSaved } from "../../lib/download";
import { formatDateTime } from "../../lib/format";
import { errorText, type OpenSource } from "./common";
import { SourceChips } from "./SourceChips";

const FORMATS: { value: ExportFormat; label: string }[] = [
  { value: "pdf", label: "PDF" },
  { value: "md", label: "Markdown" },
  { value: "html", label: "HTML" },
];

/** A saved document: rendered markdown, with copy, edit, export and delete. Mount with key={doc.id}. */
export function DocumentView({
  doc,
  onUpdated,
  onDeleted,
  onOpenSource,
}: {
  doc: AdvisorDocument;
  onUpdated: (d: AdvisorDocument) => void;
  onDeleted: (id: number) => void;
  onOpenSource?: OpenSource;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(doc.body_md);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [savedPath, setSavedPath] = useState<string | null>(null);
  const [error, setError] = useState("");

  async function copy() {
    setError("");
    setSavedPath(null);
    try {
      await navigator.clipboard.writeText(doc.body_md);
      setNotice("Copied to the clipboard.");
    } catch {
      setNotice("");
      setError("Could not copy. Select the text and copy it by hand.");
    }
  }

  async function save() {
    setBusy(true);
    setError("");
    try {
      onUpdated(await updateDocument(doc.id, { body_md: draft }));
      setEditing(false);
      setNotice("Saved.");
      setSavedPath(null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function exportAs(format: ExportFormat) {
    setError("");
    setNotice("");
    setSavedPath(null);
    try {
      const saved = await exportDocument(doc.id, format);
      if (saved.path) {
        setNotice(`Saved to ${saved.path ?? `Downloads/${saved.name}`}`);
        setSavedPath(saved.path);
      } else {
        setNotice(`Saved ${saved.name}.`);
      }
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function remove() {
    setError("");
    try {
      await deleteDocument(doc.id);
      onDeleted(doc.id);
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <Card className="min-w-0">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold break-words">{doc.title}</h2>
          <p className="text-xs text-muted">Saved {formatDateTime(doc.updated_at)}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5" role="toolbar" aria-label="Document actions">
          <Button type="button" variant="outline" size="sm" onClick={() => void copy()}><Copy aria-hidden />Copy</Button>
          <Button type="button" variant="outline" size="sm" aria-pressed={editing} onClick={() => { setDraft(doc.body_md); setEditing((v) => !v); }}>
            <Pencil aria-hidden />{editing ? "Cancel edit" : "Edit"}
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button type="button" variant="outline" size="sm"><Download aria-hidden />Export<ChevronDown aria-hidden /></Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {FORMATS.map((f) => (
                <DropdownMenuItem key={f.value} onSelect={() => void exportAs(f.value)}>{f.label}</DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <ConfirmDialog
            trigger={<Button type="button" variant="outline" size="sm"><Trash2 aria-hidden />Delete</Button>}
            title="Delete this document?"
            description="It is removed from your history. This cannot be undone."
            confirmLabel="Delete"
            onConfirm={() => void remove()}
          />
        </div>
      </div>
      {editing ? (
        <div className="space-y-2">
          <Textarea aria-label="Document text" className="min-h-96 font-mono" maxLength={MAX_DOC_BODY} value={draft} onChange={(e) => setDraft(e.target.value)} />
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" disabled={busy || !draft.trim()} onClick={() => void save()}>{busy ? "Saving..." : "Save changes"}</Button>
            <span className="text-xs text-muted">{draft.length} / {MAX_DOC_BODY}</span>
          </div>
        </div>
      ) : (
        <Markdown className="max-w-none" headingOffset={2} source={doc.body_md} sources={doc.sources} onOpenSource={onOpenSource} />
      )}
      {!editing && <SourceChips sources={doc.sources} onOpenSource={onOpenSource} />}
      <div aria-live="polite" className="mt-2 flex min-h-5 flex-wrap items-center gap-2 text-sm text-muted">
        <span className="break-all">{notice}</span>
        {savedPath && (
          <Button type="button" variant="outline" size="sm" onClick={() => void revealSaved(savedPath).catch((e) => setError(errorText(e)))}>
            Show in folder
          </Button>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    </Card>
  );
}
