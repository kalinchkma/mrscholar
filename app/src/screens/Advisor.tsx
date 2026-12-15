import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "../components/PageHeader";
import { Card } from "../components/ui";
import { ask, getSettings, MAX_QUESTION, MAX_SOP, NotConfiguredError, sopReview, strategy, type AdvisorTurn } from "../lib/advisor";

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong. Try again.";
}

/** Model output is always rendered as text; line breaks are kept with CSS. */
function AnswerText({ text }: { text: string }) {
  return <p className="break-words whitespace-pre-wrap">{text}</p>;
}

function NotConfigured({ onOpenSettings }: { onOpenSettings: () => void }) {
  return (
    <Card className="max-w-2xl">
      <h2 className="mb-1 text-lg font-semibold">Set up the AI Advisor</h2>
      <p className="mb-3 text-sm text-muted">Choose a local or cloud AI model in Settings. Everything else in MrScholar works without it.</p>
      <div><Button type="button" onClick={onOpenSettings}>Open Settings</Button></div>
    </Card>
  );
}

function AskMode({ onNotConfigured }: { onNotConfigured: () => void }) {
  const [turns, setTurns] = useState<AdvisorTurn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const turnsRef = useRef<AdvisorTurn[]>([]);

  async function send() {
    const q = input.trim();
    if (!q || busy) return;
    const history = turnsRef.current;
    const next: AdvisorTurn[] = [...history, { role: "user", content: q }];
    turnsRef.current = next;
    setTurns(next);
    setInput("");
    setError("");
    setBusy(true);
    try {
      const answer = await ask(q, history);
      turnsRef.current = [...next, { role: "assistant", content: answer }];
      setTurns(turnsRef.current);
    } catch (e) {
      if (e instanceof NotConfiguredError) onNotConfigured();
      else setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  }

  return (
    <div className="space-y-3">
      <ul aria-label="Conversation" className="space-y-2">
        {turns.map((t, i) => (
          <li key={i} className={t.role === "user" ? "ml-auto max-w-[85%] rounded-lg bg-surface-2 p-3" : "max-w-[85%] rounded-lg border border-line bg-surface p-3"}>
            <p className="mb-1 text-xs font-medium text-muted">{t.role === "user" ? "You" : "Advisor"}</p>
            <AnswerText text={t.content} />
          </li>
        ))}
      </ul>
      {busy && <p role="status" className="text-sm text-muted">Thinking...</p>}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <div className="flex flex-wrap items-end gap-2">
        <Textarea aria-label="Your question" className="min-h-20 flex-1 basis-72" maxLength={MAX_QUESTION} value={input} placeholder="Ask about scholarships, deadlines, or your plan. Enter sends, Shift+Enter adds a line."
          onChange={(e) => setInput(e.target.value)} onKeyDown={onKey} />
        <Button type="button" disabled={busy || !input.trim()} onClick={() => void send()}>Send</Button>
      </div>
    </div>
  );
}

function StrategyMode({ onNotConfigured }: { onNotConfigured: () => void }) {
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run() {
    setBusy(true);
    setError("");
    try {
      setAnswer(await strategy());
    } catch (e) {
      if (e instanceof NotConfiguredError) onNotConfigured();
      else setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">Get a suggested application strategy based on your profile and tracked applications.</p>
      <Button type="button" disabled={busy} onClick={() => void run()}>{busy ? "Working..." : "Suggest my strategy"}</Button>
      {busy && <p role="status" className="text-sm text-muted">Thinking...</p>}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {answer && <Card><AnswerText text={answer} /></Card>}
    </div>
  );
}

function SopMode({ onNotConfigured }: { onNotConfigured: () => void }) {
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
    <div className="space-y-3">
      <p className="text-sm text-muted">Paste your statement of purpose. You get feedback and suggestions, not a rewrite.</p>
      <Textarea aria-label="Statement of purpose" className="min-h-48" maxLength={MAX_SOP} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" disabled={busy || !text.trim()} onClick={() => void run()}>{busy ? "Reviewing..." : "Get feedback"}</Button>
        <span className="text-sm text-muted" aria-label="Character count">{text.length} / {MAX_SOP}</span>
      </div>
      {busy && <p role="status" className="text-sm text-muted">Thinking...</p>}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {feedback && <Card><AnswerText text={feedback} /></Card>}
    </div>
  );
}

export function Advisor({ onOpenSettings }: { onOpenSettings: () => void }) {
  const [notConfigured, setNotConfigured] = useState(false);
  useEffect(() => {
    let gone = false;
    getSettings()
      .then((s) => !gone && !s.provider && setNotConfigured(true))
      .catch(() => undefined);
    return () => {
      gone = true;
    };
  }, []);
  return (
    <div>
      <PageHeader eyebrow="Optional" title={<span className="inline-flex items-center gap-2"><Sparkles className="size-5" aria-hidden="true" />AI Advisor</span>}
        subtitle="Answers are AI-generated. Verify deadlines and requirements on the official page." />
      {notConfigured ? (
        <NotConfigured onOpenSettings={onOpenSettings} />
      ) : (
        <Tabs defaultValue="ask">
          <TabsList>
            <TabsTrigger value="ask">Ask</TabsTrigger>
            <TabsTrigger value="strategy">Strategy</TabsTrigger>
            <TabsTrigger value="sop">SOP feedback</TabsTrigger>
          </TabsList>
          <div className="mt-4 max-w-3xl">
            <TabsContent value="ask"><AskMode onNotConfigured={() => setNotConfigured(true)} /></TabsContent>
            <TabsContent value="strategy"><StrategyMode onNotConfigured={() => setNotConfigured(true)} /></TabsContent>
            <TabsContent value="sop"><SopMode onNotConfigured={() => setNotConfigured(true)} /></TabsContent>
          </div>
        </Tabs>
      )}
    </div>
  );
}
