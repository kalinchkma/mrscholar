import { useState } from "react";
import { apiJson } from "../lib/api";
import { jsonInit } from "../lib/hooks";
import {
  CITATION_STYLES, citationExportPath, exportFallbackName, researchErrorMessage,
  type CitationStyle, type CollectionInfo, type FormatOut, type ImportOut,
} from "../lib/research";
import { Button, Card, Empty, Loading } from "../components/ui";
import { DownloadButton } from "../components/DownloadButton";
import { Separator } from "@/components/ui/separator";
import { Check, Copy } from "lucide-react";
import { InlineError, TextAreaField } from "./parts";
import { SearchSelect } from "@/components/SearchSelect";

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("done");
    } catch {
      setState("failed");
    }
  }
  return (
    <span className="inline-flex items-center gap-2">
      <Button onClick={() => void copy()}>{state === "done" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}Copy all</Button>
      <span role="status" className="text-sm text-muted">{state === "done" ? "Copied" : state === "failed" ? "Copy failed. Select the text and copy it by hand." : ""}</span>
    </span>
  );
}

export function CiteTab({ collections, onImported }: { collections: CollectionInfo[]; onImported: () => void }) {
  const [picked, setPicked] = useState("");
  const [style, setStyle] = useState<CitationStyle | "">("apa");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refs, setRefs] = useState<FormatOut>();
  const [bib, setBib] = useState("");
  const [importBusy, setImportBusy] = useState(false);
  const [importError, setImportError] = useState("");
  const [imported, setImported] = useState<ImportOut>();
  const cid = picked && collections.some((c) => String(c.id) === picked) ? picked : collections[0] ? String(collections[0].id) : "";
  const options = collections.map((c) => ({ value: String(c.id), label: c.name }));

  async function format() {
    if (!style) return;
    setBusy(true);
    setError("");
    try {
      setRefs(await apiJson<FormatOut>("/citations/format", jsonInit("POST", { style, collection_id: Number(cid) })));
    } catch (e) {
      setError(researchErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function doImport() {
    setImportBusy(true);
    setImportError("");
    setImported(undefined);
    try {
      const body: Record<string, unknown> = { bibtex: bib };
      if (cid) body.collection_id = Number(cid);
      setImported(await apiJson<ImportOut>("/citations/import", jsonInit("POST", body)));
      onImported();
    } catch (e) {
      setImportError(researchErrorMessage(e));
    } finally {
      setImportBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      {collections.length === 0 && <Empty>Create a collection in the Library tab first. Citations are made from the papers in a collection.</Empty>}
      {collections.length > 0 && (
        <Card className="flex flex-col gap-3">
          <div className="max-w-sm"><SearchSelect label="Collection" value={cid} onChange={setPicked} options={options} required placeholder="Choose a collection" /></div>
          <section aria-label="Export" className="flex flex-wrap items-center gap-3">
            <h2 className="text-base font-semibold">Export</h2>
            <DownloadButton path={citationExportPath("bibtex", Number(cid))} fallbackName={exportFallbackName("bibtex")}>Download BibTeX</DownloadButton>
            <DownloadButton path={citationExportPath("ris", Number(cid))} fallbackName={exportFallbackName("ris")}>Download RIS</DownloadButton>
          </section>
          <section aria-label="Formatted references" className="flex flex-col gap-2">
            <Separator />
            <h2 className="text-base font-semibold">Formatted references</h2>
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-48"><SearchSelect label="Style" value={style} onChange={(v) => setStyle(v as CitationStyle | "")} options={CITATION_STYLES} placeholder="Choose a style" /></div>
              <Button variant="primary" disabled={busy || !style} onClick={() => void format()}>{busy ? "Formatting..." : "Format references"}</Button>
              {refs && refs.items.length > 0 && <CopyButton text={refs.items.map((i) => i.text).join("\n\n")} />}
            </div>
            {busy && <Loading what="Formatting" />}
            {error && <InlineError>{error}</InlineError>}
            {refs && (refs.items.length === 0 ? <Empty>This collection has no papers yet.</Empty> : (
              <ol aria-label={`References in ${refs.style} style`} className="list-decimal space-y-2 pl-6 text-sm">
                {refs.items.map((i) => <li key={i.paper_id} className="break-words">{i.text}</li>)}
              </ol>
            ))}
          </section>
        </Card>
      )}
      <Card>
        <form aria-label="Import BibTeX" className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); if (bib.trim() && !importBusy) void doImport(); }}>
          <h2 className="text-base font-semibold">Import BibTeX</h2>
          <TextAreaField id="bibtex" label={`Paste BibTeX entries${cid ? " (they are also added to the collection above)" : ""}`} rows={8} mono value={bib} onChange={setBib} />
          <div><Button type="submit" disabled={!bib.trim() || importBusy}>{importBusy ? "Importing..." : "Import"}</Button></div>
          {importError && <InlineError>{importError}</InlineError>}
          {imported && (
            <div role="status" className="text-sm">
              <p>Imported {imported.imported}, skipped {imported.skipped}.</p>
              {imported.warnings.length > 0 && <ul className="list-disc pl-5 text-warn">{imported.warnings.map((w, i) => <li key={i} className="break-words">{w}</li>)}</ul>}
            </div>
          )}
        </form>
      </Card>
    </div>
  );
}
