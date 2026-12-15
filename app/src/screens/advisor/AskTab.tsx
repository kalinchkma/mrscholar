import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { MessageSquarePlus, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Markdown } from "../../components/Markdown";
import { ask, MAX_QUESTION, NotConfiguredError } from "../../lib/advisor";
import { loadChat, saveChat, type ChatMessage } from "./chatStore";
import { errorText, type OnNavigate, type OpenSource } from "./common";
import { ReadinessNote } from "./Readiness";
import type { Readiness } from "../../lib/advisor";
import { SourceChips } from "./SourceChips";

export const STARTERS = ["Which scholarships fit me best?", "Professors working on my research topic", "What should I do this week?"];

export function AskTab({ onNotConfigured, onOpenSource, onNavigate, onReadiness }: { onNotConfigured: () => void; onOpenSource?: OpenSource; onNavigate?: OnNavigate; onReadiness?: (r: Readiness) => void }) {
  const [messages, setMessages] = useState<ChatMessage[]>(loadChat);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const messagesRef = useRef<ChatMessage[]>(messages);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, busy]);

  function commit(next: ChatMessage[]) {
    messagesRef.current = next;
    setMessages(next);
    saveChat(next);
  }

  async function send(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    const history = messagesRef.current.map((m) => ({ role: m.role, content: m.content }));
    commit([...messagesRef.current, { role: "user", content: q }]);
    setInput("");
    setError("");
    setBusy(true);
    try {
      const r = await ask(q, history);
      commit([...messagesRef.current, { role: "assistant", content: r.answer, sources: r.sources, ...(r.readiness ? { readiness: r.readiness } : {}) }]);
      if (r.readiness) onReadiness?.(r.readiness);
    } catch (e) {
      if (e instanceof NotConfiguredError) onNotConfigured();
      else setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  function newChat() {
    commit([]);
    setError("");
    setInput("");
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send(input);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-muted">Answers use your profile and the opportunities, professors and papers saved in MrScholar.</p>
        <Button type="button" variant="outline" size="sm" disabled={busy || messages.length === 0} onClick={newChat}><MessageSquarePlus aria-hidden />New chat</Button>
      </div>
      {messages.length === 0 && !busy ? (
        <section aria-label="Suggested questions" className="rounded-lg border border-dashed border-line bg-surface-2/40 p-4">
          <p className="mb-2 text-sm font-medium">Not sure where to start? Try one of these.</p>
          <ul className="flex flex-wrap gap-2">
            {STARTERS.map((s) => (
              <li key={s}><Button type="button" variant="outline" size="sm" onClick={() => void send(s)}>{s}</Button></li>
            ))}
          </ul>
        </section>
      ) : (
        <ul aria-label="Conversation" className="space-y-3">
          {messages.map((m, i) => (
            <li key={i} className={m.role === "user" ? "ml-auto max-w-[85%] rounded-lg bg-accent-soft p-3" : "max-w-full rounded-lg border border-line bg-surface p-3 sm:max-w-[92%]"}>
              <p className="mb-1 text-xs font-medium text-muted">{m.role === "user" ? "You" : "Advisor"}</p>
              {m.role === "user" ? (
                <p className="break-words whitespace-pre-wrap">{m.content}</p>
              ) : (
                <>
                  <Markdown className="max-w-none" source={m.content} sources={m.sources ?? []} onOpenSource={onOpenSource} />
                  <SourceChips sources={m.sources ?? []} onOpenSource={onOpenSource} />
                  <ReadinessNote readiness={m.readiness} onNavigate={onNavigate} />
                </>
              )}
            </li>
          ))}
          {busy && (
            <li role="status" className="max-w-[92%] rounded-lg border border-line bg-surface p-3">
              <span className="sr-only">Thinking...</span>
              <span aria-hidden className="flex gap-1">
                {[0, 150, 300].map((d) => <span key={d} className="size-2 animate-bounce rounded-full bg-muted" style={{ animationDelay: `${d}ms` }} />)}
              </span>
            </li>
          )}
        </ul>
      )}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <div ref={endRef} />
      <div className="flex flex-wrap items-end gap-2">
        <Textarea aria-label="Your question" className="min-h-20 flex-1 basis-72" maxLength={MAX_QUESTION} value={input}
          placeholder="Ask about scholarships, deadlines, or your plan. Enter sends, Shift+Enter adds a line."
          onChange={(e) => setInput(e.target.value)} onKeyDown={onKey} />
        <Button type="button" disabled={busy || !input.trim()} onClick={() => void send(input)}><Send aria-hidden />Send</Button>
      </div>
    </div>
  );
}
