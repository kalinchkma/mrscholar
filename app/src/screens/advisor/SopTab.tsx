import { useId, useState } from "react";
import { PenLine } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Markdown } from "../../components/Markdown";
import { Card, Empty } from "../../components/ui";
import { MAX_NOTES, MAX_SOP, NotConfiguredError, SOP_WORDS_DEFAULT, SOP_WORDS_MAX, SOP_WORDS_MIN, sopDraft, sopReview, type AdvisorDocument, type Readiness, type SopDraftInput, type SopTone } from "../../lib/advisor";
import { errorText, useDocuments, type OnNavigate, type OpenSource } from "./common";
import { ReadinessNote } from "./Readiness";
import { DocList } from "./DocList";
import { DocumentView } from "./DocumentView";
import { GeneratingSkeleton } from "./StrategyTab";
import { SELECT_CLASS, TargetPicker, type Target } from "./TargetPicker";

const TONES: { value: SopTone; label: string }[] = [
  { value: "formal", label: "Formal" },
  { value: "warm", label: "Warm" },
  { value: "concise", label: "Concise" },
];

function WriteMode({ onNotConfigured, onOpenSource, onNavigate, onReadiness }: { onNotConfigured: () => void; onOpenSource?: OpenSource; onNavigate?: OnNavigate; onReadiness?: (r: Readiness) => void }) {
  const id = useId();
  const docs = useDocuments("sop");
  const [target, setTarget] = useState<Target | null>(null);
  const [words, setWords] = useState(SOP_WORDS_DEFAULT);
  const [tone, setTone] = useState<SopTone>("formal");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const current = docs.docs.find((d) => d.id === selected) ?? null;

  async function run() {
    const input: SopDraftInput = { words, tone, notes };
    if (target) input[`${target.kind}_id`] = target.id;
    setBusy(true);
    setError("");
    try {
      const d = await sopDraft(input);
      docs.upsert(d);
      if (d.readiness) onReadiness?.(d.readiness);
      setSelected(d.id);
    } catch (e) {
      if (e instanceof NotConfiguredError) onNotConfigured();
      else setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)] xl:grid-cols-[18rem_minmax(0,1fr)]">
      <aside className="order-2 lg:order-1">
        <DocList title="Past statements" docs={docs.docs} loading={docs.loading} error={docs.error} selectedId={selected} emptyText="No statements yet. Write your first one."
          onSelect={(d: AdvisorDocument) => setSelected(d.id)} onRetry={docs.reload} />
      </aside>
      <div className="order-1 min-w-0 space-y-3 lg:order-2">
        <Card>
          <p className="mb-3 text-sm text-muted">The draft uses your profile and the target you pick. Edit it before you use it, and keep it truthful.</p>
          <div className="space-y-4">
            <TargetPicker value={target} onChange={setTarget} />
            <div className="flex flex-wrap gap-4">
              <div className="min-w-56 flex-1 space-y-1.5">
                <Label htmlFor={`${id}-words`}>Length: {words} words</Label>
                <input id={`${id}-words`} type="range" className="w-full accent-[var(--color-accent)]" min={SOP_WORDS_MIN} max={SOP_WORDS_MAX} step={50} value={words}
                  onChange={(e) => setWords(Number(e.target.value))} />
              </div>
              <div className="min-w-40 space-y-1.5">
                <Label htmlFor={`${id}-tone`}>Tone</Label>
                <select id={`${id}-tone`} className={SELECT_CLASS} value={tone} onChange={(e) => setTone(e.target.value as SopTone)}>
                  {TONES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor={`${id}-notes`}>Notes (optional)</Label>
              <Textarea id={`${id}-notes`} className="min-h-20" maxLength={MAX_NOTES} value={notes} placeholder="Points to include, experiences to highlight." onChange={(e) => setNotes(e.target.value)} />
            </div>
            <Button type="button" disabled={busy} onClick={() => void run()}><PenLine aria-hidden />{busy ? "Writing..." : "Generate draft"}</Button>
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          </div>
        </Card>
        {busy ? <GeneratingSkeleton label="Writing your draft..." /> : current ? <DocumentView key={current.id} doc={current} onUpdated={docs.upsert}
          onDeleted={(i) => { docs.remove(i); setSelected(null); }} onOpenSource={onOpenSource} /> : <Empty>Generate a draft or pick one from your history.</Empty>}
        {!busy && current && <ReadinessNote readiness={current.readiness ?? undefined} onNavigate={onNavigate} />}
      </div>
    </div>
  );
}

function ReviewMode({ onNotConfigured }: { onNotConfigured: () => void }) {
  const [text, setText] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run() {
    setBusy(true);
    setError("");
    try {
      setFeedback(await sopReview(text));
    } catch (e) {
      if (e instanceof NotConfiguredError) onNotConfigured();
      else setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-3xl space-y-3">
      <p className="text-sm text-muted">Paste your statement of purpose. You get feedback and suggestions, not a rewrite.</p>
      <Textarea aria-label="Statement of purpose" className="min-h-48" maxLength={MAX_SOP} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" disabled={busy || !text.trim()} onClick={() => void run()}>{busy ? "Reviewing..." : "Get feedback"}</Button>
        <span className="text-sm text-muted" aria-label="Character count">{text.length} / {MAX_SOP}</span>
      </div>
      {busy && <GeneratingSkeleton label="Reviewing your statement..." />}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {feedback && !busy && <Card><Markdown className="max-w-none" source={feedback} /></Card>}
    </div>
  );
}

export function SopTab({ onNotConfigured, onOpenSource, onNavigate, onReadiness }: { onNotConfigured: () => void; onOpenSource?: OpenSource; onNavigate?: OnNavigate; onReadiness?: (r: Readiness) => void }) {
  return (
    <Tabs defaultValue="write">
      <TabsList>
        <TabsTrigger value="write">Write</TabsTrigger>
        <TabsTrigger value="review">Review</TabsTrigger>
      </TabsList>
      <div className="mt-4">
        <TabsContent value="write"><WriteMode onNotConfigured={onNotConfigured} onOpenSource={onOpenSource} onNavigate={onNavigate} onReadiness={onReadiness} /></TabsContent>
        <TabsContent value="review"><ReviewMode onNotConfigured={onNotConfigured} /></TabsContent>
      </div>
    </Tabs>
  );
}
