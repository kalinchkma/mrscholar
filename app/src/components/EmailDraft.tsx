import { useState } from "react";
import { apiJson } from "../lib/api";
import { jsonInit, useApiQuery } from "../lib/hooks";
import { toIsoDate } from "../lib/format";
import { buildMailto, dateToFollowUp, findGaps, splitGaps } from "../lib/professors";
import type { DraftOut, OutreachEmail, Page, Professor, Template } from "../lib/types";
import { openExternal } from "../lib/safeLink";
import { inTauri } from "../lib/tauri";
import { SearchSelect } from "./SearchSelect";
import { Badge, Button, Card, ErrorBox, Loading, TextField } from "./ui";

const TEXTAREA = "w-full min-h-64 rounded-md border border-line bg-surface p-2 font-mono text-sm text-fg";

/** Pick a template and generate a draft for one professor. */
export function DraftStarter({ professor, onCreated }: { professor: Professor; onCreated: (d: DraftOut) => void }) {
  const templates = useApiQuery<Page<Template>>("/templates?kind=professor_email&limit=100");
  const [key, setKey] = useState("");
  const [days, setDays] = useState("12");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();

  async function generate() {
    setBusy(true);
    setError(undefined);
    try {
      const n = Number(days);
      const body = { template_key: key, ...(Number.isInteger(n) && n >= 1 && n <= 90 ? { follow_up_days: n } : {}) };
      onCreated(await apiJson<DraftOut>(`/professors/${professor.id}/draft-email`, jsonInit("POST", body)));
    } catch (e) {
      setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setBusy(false);
    }
  }

  if (templates.loading) return <Loading what="Loading templates" />;
  if (templates.error) return <ErrorBox error={templates.error} onRetry={templates.reload} />;
  const items = templates.data?.items ?? [];
  return (
    <div className="flex flex-col gap-3">
      {items.length === 0 ? (
        <p className="text-muted">No email templates yet.</p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <SearchSelect label="Template" value={key} onChange={setKey} options={items.map((t) => ({ value: t.name, label: t.name }))} required placeholder="Choose a template" />
          <TextField label="Follow-up after (days)" type="number" value={days} onChange={setDays} hint="1 to 90" />
        </div>
      )}
      <div>
        <Button variant="primary" disabled={!key || busy} onClick={() => void generate()}>
          {busy ? "Generating..." : "Generate draft"}
        </Button>
      </div>
      {error && <ErrorBox error={error} />}
    </div>
  );
}

/** Editor for one outreach email: highlights unfilled gaps, copy, open in mail app, mark as sent. */
export function EmailEditor({ email: initial, professor, onChanged }: { email: OutreachEmail; professor: Professor; onChanged: () => void }) {
  const [email, setEmail] = useState(initial);
  const [subject, setSubject] = useState(initial.subject);
  const [body, setBody] = useState(initial.body);
  const [followUp, setFollowUp] = useState(initial.follow_up_at ? toIsoDate(new Date(initial.follow_up_at)) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const [note, setNote] = useState("");

  const gaps = findGaps(`${subject}\n${body}`);
  const dirty = subject !== email.subject || body !== email.body;
  const mailto = buildMailto(professor.email, subject, body);

  async function patch(change: Partial<OutreachEmail>, message: string) {
    setBusy(true);
    setError(undefined);
    try {
      const saved = await apiJson<OutreachEmail>(`/outreach-emails/${email.id}`, jsonInit("PATCH", change));
      setEmail(saved);
      setNote(message);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setBusy(false);
    }
  }

  const save = () => void patch({ subject, body }, "Saved.");
  const markSent = () =>
    void patch(
      {
        subject,
        body,
        status: "sent",
        sent_at: new Date().toISOString(),
        follow_up_at: followUp ? dateToFollowUp(followUp) : null,
      },
      "Marked as sent.",
    );

  async function copy() {
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
      setNote("Copied to the clipboard.");
    } catch {
      setNote("");
      setError(new Error("Could not copy. Select the text and copy it yourself."));
    }
  }

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">Email to {professor.name}</h3>
        <Badge tone={email.status === "draft" ? "plain" : "good"}>{email.status.replace(/_/g, " ")}</Badge>
      </div>
      {gaps.length > 0 && (
        <div role="alert" className="rounded-md border border-warn p-3 text-sm text-warn">
          This draft still has {gaps.length} {gaps.length === 1 ? "gap" : "gaps"} to fill in. Replace every highlighted marker before you send it.
        </div>
      )}
      <TextField label="Subject" value={subject} onChange={setSubject} />
      <div className="flex flex-col gap-1">
        <label htmlFor={`body-${email.id}`} className="text-sm font-medium">Message</label>
        <textarea id={`body-${email.id}`} className={TEXTAREA} value={body} onChange={(e) => setBody(e.target.value)} maxLength={20000} />
      </div>
      <div>
        <p className="text-sm font-medium">Preview (gaps highlighted)</p>
        <p data-testid="preview" className="mt-1 rounded-md border border-line bg-surface-2 p-2 text-sm break-words whitespace-pre-wrap">
          {splitGaps(body).map((s, i) =>
            s.gap ? (
              <mark key={i} className="rounded bg-warn/30 px-0.5 font-semibold text-fg underline decoration-warn">
                {s.text}
              </mark>
            ) : (
              <span key={i}>{s.text}</span>
            ),
          )}
        </p>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <Button disabled={busy || !dirty} onClick={save}>Save changes</Button>
        <Button onClick={() => void copy()}>Copy to clipboard</Button>
        {mailto ? (
          <a
            href={mailto}
            onClick={(e) => {
              if (!inTauri()) return;
              e.preventDefault();
              void openExternal(mailto).catch(() => undefined);
            }}
            className="inline-flex min-h-9 items-center rounded-md border border-line bg-surface-2 px-3 py-1.5 text-sm font-medium text-fg hover:bg-line/40">
            Open in mail app
          </a>
        ) : (
          <span className="text-sm text-muted">{professor.email ? "The saved email address looks invalid, so the mail app link is off." : "Add the professor's email below to open your mail app."}</span>
        )}
      </div>
      <p className="text-xs text-muted">MrScholar never sends email for you. Send it yourself from your own mail app, one personal email at a time.</p>
      {email.status === "draft" && (
        <div className="flex flex-wrap items-end gap-2 border-t border-line pt-3">
          <TextField label="Follow-up date" type="date" value={followUp} onChange={setFollowUp} />
          <Button variant="primary" disabled={busy} onClick={markSent}>I sent it</Button>
        </div>
      )}
      <p role="status" className="text-sm text-muted">{note}</p>
      {error && <ErrorBox error={error} />}
    </Card>
  );
}
