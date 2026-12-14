import { useState } from "react";
import { apiJson } from "../lib/api";
import { jsonInit } from "../lib/hooks";
import { refStatus, researchErrorMessage, type CollectionInfo, type RefCheckOut, type SimilarityOut } from "../lib/research";
import { Badge, Button, Card, Empty, Loading, SelectField } from "../components/ui";

function TextArea({ id, label, value, onChange, hint }: { id: string; label: string; value: string; onChange: (v: string) => void; hint: string }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <textarea id={id} rows={8} className="w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-fg" value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={`${id}-h`} />
      <span id={`${id}-h`} className="text-xs text-muted">{hint}</span>
    </div>
  );
}

function References() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [out, setOut] = useState<RefCheckOut>();
  async function run() {
    setBusy(true);
    setError("");
    try {
      setOut(await apiJson<RefCheckOut>("/research-check/references", jsonInit("POST", { text })));
    } catch (e) {
      setError(researchErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <form aria-label="Check references" className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim() && !busy) void run(); }}>
        <h2 className="text-lg font-semibold">Reference check</h2>
        <TextArea id="ref-text" label="Paste your reference list" value={text} onChange={setText} hint="One reference per line or paragraph, at most 50. Each is looked up in Crossref and OpenAlex." />
        <div><Button type="submit" variant="primary" disabled={!text.trim() || busy}>{busy ? "Checking..." : "Check references"}</Button></div>
      </form>
      <div aria-live="polite" className="mt-3">
        {busy && <Loading what="Checking references, this can take a minute" />}
        {error && <p role="alert" className="text-danger">{error}</p>}
        {!busy && out && (out.items.length === 0 ? <Empty>No references were found in that text.</Empty> : (
          <div className="overflow-x-auto">
            <p className="mb-1 text-sm text-muted">{out.total} reference{out.total === 1 ? "" : "s"}: {Object.entries(out.counts).map(([k, n]) => `${refStatus(k).text} ${n}`).join(", ")}</p>
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Reference check results</caption>
              <thead><tr>{["#", "Reference", "Status", "Details"].map((h) => <th key={h} scope="col" className="border-b border-line px-2 py-1 font-medium text-muted">{h}</th>)}</tr></thead>
              <tbody>
                {out.items.map((r) => {
                  const st = refStatus(r.status);
                  return (
                    <tr key={r.index} className="align-top">
                      <td className="border-b border-line/50 px-2 py-1">{r.index}</td>
                      <td className="border-b border-line/50 px-2 py-1 break-words">{r.raw}</td>
                      <td className="border-b border-line/50 px-2 py-1"><Badge tone={st.tone}>{st.text}</Badge></td>
                      <td className="border-b border-line/50 px-2 py-1 break-words">
                        {r.match && <p>Closest record: {r.match.title}{r.match.year ? ` (${r.match.year})` : ""}</p>}
                        {r.reasons.map((x, i) => <p key={i} className="text-muted">{x}</p>)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ))}
      </div>
    </Card>
  );
}

function Similarity({ collections }: { collections: CollectionInfo[] }) {
  const [text, setText] = useState("");
  const [cid, setCid] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [out, setOut] = useState<SimilarityOut>();
  async function run() {
    setBusy(true);
    setError("");
    try {
      const body: Record<string, unknown> = { text };
      if (cid) body.collection_id = Number(cid);
      setOut(await apiJson<SimilarityOut>("/research-check/similarity", jsonInit("POST", body)));
    } catch (e) {
      setError(researchErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <form aria-label="Check draft similarity" className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim() && !busy) void run(); }}>
        <h2 className="text-lg font-semibold">Draft similarity check</h2>
        <p role="note" className="rounded-md border border-line bg-surface-2 p-3 text-sm">
          This is a self-check, not an official plagiarism tool. It only compares your draft with the abstracts and notes of papers in your own library, so it can miss sources and can flag harmless overlap. It does not replace your university's plagiarism check.
        </p>
        <TextArea id="draft-text" label="Paste your draft" value={text} onChange={setText} hint="Passages that closely match a paper in your library are listed with a suggestion." />
        <div className="max-w-sm">
          <SelectField label="Compare with" value={cid} onChange={setCid} any="All papers in my library" options={collections.map((c) => ({ value: String(c.id), label: c.name }))} />
        </div>
        <div><Button type="submit" variant="primary" disabled={!text.trim() || busy}>{busy ? "Checking..." : "Check draft"}</Button></div>
      </form>
      <div aria-live="polite" className="mt-3">
        {busy && <Loading what="Comparing" />}
        {error && <p role="alert" className="text-danger">{error}</p>}
        {!busy && out && (
          <div className="flex flex-col gap-3">
            <p className="text-sm">{out.word_count} words, {Math.round(out.overlap_ratio * 100)}% in matching passages. {out.note}</p>
            {out.passages.length === 0 ? <Empty>No close matching passages found.</Empty> : (
              <ul aria-label="Matching passages" className="grid gap-3">
                {out.passages.map((p, i) => (
                  <li key={i} className="rounded-lg border border-line bg-surface p-3 text-sm">
                    <blockquote className="border-l-4 border-warn pl-3 break-words">{p.text}</blockquote>
                    <p className="mt-1"><span className="font-medium">Matched paper:</span> {p.paper_title} <span className="text-muted">({p.word_count} words)</span></p>
                    <p className="text-muted">{p.suggestion}</p>
                  </li>
                ))}
              </ul>
            )}
            {out.papers.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <caption className="pb-1 text-left font-semibold">Papers closest to your draft</caption>
                  <thead><tr>{["Paper", "Similarity", "Passages", ""].map((h, i) => <th key={i} scope="col" className="border-b border-line px-2 py-1 font-medium text-muted">{h}</th>)}</tr></thead>
                  <tbody>
                    {out.papers.map((p) => (
                      <tr key={p.paper_id}>
                        <td className="border-b border-line/50 px-2 py-1 break-words">{p.title}</td>
                        <td className="border-b border-line/50 px-2 py-1">{p.cosine.toFixed(2)}</td>
                        <td className="border-b border-line/50 px-2 py-1">{p.overlapping_passages}</td>
                        <td className="border-b border-line/50 px-2 py-1">{p.flagged && <Badge tone="warn">High similarity</Badge>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

export function CheckTab({ collections }: { collections: CollectionInfo[] }) {
  return (
    <div className="flex flex-col gap-4">
      <References />
      <Similarity collections={collections} />
    </div>
  );
}
