import { useState } from "react";
import { apiJson } from "../../lib/api";
import { researchErrorMessage } from "../../lib/research";
import type { AuthorHit, AuthorPage } from "../../lib/types-research";
import { SafeLink } from "../../components/SafeLink";
import { Building2, ExternalLink, FileText, Quote } from "lucide-react";
import { Badge, Button, Card, Empty, Loading, Pager, TextField } from "../../components/ui";
import { InlineError, MetaItem } from "../parts";

const LIMIT = 10;

export function AuthorsTab({ onPapers, onProfessor }: { onPapers: (name: string) => void; onProfessor: (id: number) => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<AuthorPage>();

  async function run(p: number) {
    const q = name.trim();
    if (q.length < 2) return setError("Type at least two letters of the author name.");
    setBusy(true);
    setError("");
    try {
      setResult(await apiJson<AuthorPage>(`/papers/search/authors?${new URLSearchParams({ q, limit: String(LIMIT), page: String(p) })}`));
      setPage(p);
    } catch (e) {
      setError(researchErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form role="search" aria-label="Search authors" className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (!busy) void run(1); }}>
          <div className="min-w-48 flex-1"><TextField label="Author name" value={name} onChange={setName} /></div>
          <Button type="submit" variant="primary" disabled={busy}>{busy ? "Searching..." : "Find authors"}</Button>
        </form>
      </Card>
      <div aria-live="polite">
        {busy && <Loading what="Searching authors" />}
        {error && <InlineError>{error}</InlineError>}
        {!busy && result && (result.items.length === 0 ? <Empty>No authors matched that name.</Empty> : (
          <>
            <p className="mb-3 text-sm font-medium text-muted">{result.total.toLocaleString()} author{result.total === 1 ? "" : "s"}</p>
            <ul aria-label="Authors" className="grid gap-3">
              {result.items.map((a) => <AuthorCard key={a.openalex_id} a={a} onPapers={onPapers} onProfessor={onProfessor} />)}
            </ul>
            <Pager total={result.total} limit={LIMIT} offset={(page - 1) * LIMIT} onChange={(o) => void run(o / LIMIT + 1)} />
          </>
        ))}
        {!busy && !result && !error && <Empty>Search for an author to see their institution and how much they have published.</Empty>}
      </div>
    </div>
  );
}

function AuthorCard({ a, onPapers, onProfessor }: { a: AuthorHit; onPapers: (name: string) => void; onProfessor: (id: number) => void }) {
  return (
    <li className="list-none">
      <Card>
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-semibold break-words">{a.name}</h3>
          {a.professor_id != null && <Badge tone="gold">In professor directory</Badge>}
        </div>
        <MetaItem icon={Building2} className="mt-1 text-sm">{a.institutions.length ? a.institutions.join(", ") : a.institution ?? "Affiliation unknown"}{a.institution_country ? ` (${a.institution_country})` : ""}</MetaItem>
        <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <MetaItem icon={FileText} className="text-sm">{a.works_count != null ? `${a.works_count.toLocaleString()} works` : "works unknown"}</MetaItem>
          {a.citations != null && <MetaItem icon={Quote} className="text-sm">{a.citations.toLocaleString()} citations</MetaItem>}
          {a.orcid && <span className="inline-flex items-center gap-1"><ExternalLink className="size-3.5 text-muted" aria-hidden="true" /><SafeLink href={a.orcid}>ORCID</SafeLink></span>}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => onPapers(a.name)}>See their papers</Button>
          {a.professor_id != null && <Button onClick={() => onProfessor(a.professor_id as number)}>Open professor profile</Button>}
        </div>
      </Card>
    </li>
  );
}
