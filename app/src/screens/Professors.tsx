import { useEffect, useState } from "react";
import { apiJson } from "../lib/api";
import { splitList } from "../lib/format";
import { jsonInit, useApiQuery } from "../lib/hooks";
import { loadActiveInterest } from "../lib/onboarding";
import { ACCEPTING_LABEL, discoverErrorMessage, dueCount } from "../lib/professors";
import type { DiscoverIn, DiscoverOut, OutreachEmail, Page, Professor, UniversityFull } from "../lib/types";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageTitle, SelectField, TextField } from "../components/ui";
import { Outreach } from "./Outreach";
import { ProfessorDetail } from "./ProfessorDetail";

type View = "directory" | "outreach";

export function Professors() {
  const [view, setView] = useState<View>("directory");
  const [openId, setOpenId] = useState<number | null>(null);
  const emails = useApiQuery<Page<OutreachEmail>>("/outreach-emails?limit=200");
  const due = dueCount(emails.data?.items ?? []);

  if (openId !== null) return <ProfessorDetail key={openId} id={openId} onBack={() => setOpenId(null)} />;
  return (
    <div>
      <PageTitle>Professors</PageTitle>
      <p className="mb-4 rounded-md border border-line bg-surface-2 p-3 text-sm" role="note">
        Write to one professor at a time, in your own words, and send it yourself from your own mail app. Mass emails get ignored and can get your address marked as spam, so MrScholar has no bulk sending.
        {due > 0 && <strong className="block pt-1 text-warn">{due} {due === 1 ? "follow-up is" : "follow-ups are"} due. See Outreach.</strong>}
      </p>
      <div role="group" aria-label="Professors views" className="mb-4 flex gap-2">
        <Button variant={view === "directory" ? "primary" : "secondary"} aria-pressed={view === "directory"} onClick={() => setView("directory")}>Directory</Button>
        <Button variant={view === "outreach" ? "primary" : "secondary"} aria-pressed={view === "outreach"} onClick={() => setView("outreach")}>Outreach{due > 0 ? ` (${due} due)` : ""}</Button>
      </div>
      {view === "directory" ? <Directory onOpen={setOpenId} /> : <Outreach onOpenProfessor={setOpenId} />}
    </div>
  );
}

function Directory({ onOpen }: { onOpen: (id: number) => void }) {
  const [uniQuery, setUniQuery] = useState("");
  const [uniSearch, setUniSearch] = useState("");
  const [uniId, setUniId] = useState("");
  const [topics, setTopics] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<DiscoverOut>();

  useEffect(() => {
    const t = setTimeout(() => setUniSearch(uniQuery.trim()), 250);
    return () => clearTimeout(t);
  }, [uniQuery]);

  useEffect(() => {
    let cancelled = false;
    loadActiveInterest()
      .then((i) => !cancelled && i && setTopics((cur) => cur || i.topics.join(", ")))
      .catch(() => undefined); // topics stay empty; the user can type them
    return () => {
      cancelled = true;
    };
  }, []);

  const unis = useApiQuery<Page<UniversityFull>>(`/universities?limit=30&q=${encodeURIComponent(uniSearch)}`);
  const params = new URLSearchParams({ limit: "50" });
  if (uniId) params.set("university_id", uniId);
  if (q.trim()) params.set("q", q.trim());
  const list = useApiQuery<Page<Professor>>(`/professors?${params.toString()}`);

  const topicList = splitList(topics);
  async function discover() {
    setBusy(true);
    setError("");
    setResult(undefined);
    try {
      const body: DiscoverIn = { university_id: Number(uniId), topics: topicList };
      setResult(await apiJson<DiscoverOut>("/professors/discover", jsonInit("POST", body)));
      list.reload();
    } catch (e) {
      setError(discoverErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <form role="search" aria-label="Find professors" className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (uniId && topicList.length && !busy) void discover(); }}>
          <TextField label="Search universities" value={uniQuery} onChange={setUniQuery} placeholder="Name of a university" />
          <SelectField
            label="University"
            value={uniId}
            onChange={setUniId}
            any="Choose a university"
            options={(unis.data?.items ?? []).map((u) => ({ value: String(u.id), label: u.country ? `${u.name} (${u.country})` : u.name }))}
          />
          <div className="sm:col-span-2">
            <TextField label="Research topics" value={topics} onChange={setTopics} hint="Separate topics with commas. Filled from your interests." />
          </div>
          <div className="flex items-center gap-3 sm:col-span-2">
            <Button type="submit" variant="primary" disabled={!uniId || !topicList.length || busy}>{busy ? "Searching, this can take a minute..." : "Find professors"}</Button>
            {busy && <span role="status" className="text-sm text-muted">Asking OpenAlex for authors and papers...</span>}
          </div>
          {error && <p role="alert" className="text-danger sm:col-span-2">{error}</p>}
          {result && <p role="status" className="text-sm sm:col-span-2">Found {result.professor_ids.length} professors: {result.created} new, {result.updated} updated.</p>}
        </form>
      </Card>

      <TextField label="Filter the list by name" value={q} onChange={setQ} />
      {list.loading ? <Loading what="Loading professors" /> : list.error ? <ErrorBox error={list.error} onRetry={list.reload} /> : !list.data?.items.length ? (
        <Empty>No professors yet. Choose a university and press "Find professors".</Empty>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2" aria-label="Professors">
          {list.data.items.map((p) => {
            const acc = ACCEPTING_LABEL[p.accepting_status];
            return (
              <li key={p.id} className="rounded-lg border border-line bg-surface p-3">
                <button type="button" className="text-left font-semibold break-words underline-offset-2 hover:underline" onClick={() => onOpen(p.id)}>{p.name}</button>
                <p className="text-sm break-words text-muted">{[p.position, p.department].filter(Boolean).join(" - ") || "No department listed"}</p>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <Badge tone={acc.tone}>{acc.text}</Badge>
                  <span className="text-xs text-muted">
                    {p.citations != null ? `${p.citations.toLocaleString()} citations` : "citations unknown"}
                    {p.h_index != null ? `, h-index ${p.h_index}` : ""}
                  </span>
                </div>
                {p.topics.length > 0 && <p className="mt-1 text-xs break-words text-muted">{p.topics.slice(0, 6).join(", ")}</p>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
