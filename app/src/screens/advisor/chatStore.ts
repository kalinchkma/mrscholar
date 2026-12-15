import { parseReadiness, type Readiness, type Source } from "../../lib/advisor";

export const CHAT_KEY = "mrscholar.advisor.chat";
export const MAX_STORED = 50;

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  readiness?: Readiness;
}

function isSource(x: unknown): x is Source {
  const s = x as Source;
  return !!s && typeof s === "object" && ["opportunity", "professor", "paper"].includes(s.kind) && typeof s.id === "number" && typeof s.title === "string";
}

function isMessage(x: unknown): x is ChatMessage {
  const m = x as ChatMessage;
  return !!m && typeof m === "object" && (m.role === "user" || m.role === "assistant") && typeof m.content === "string";
}

/** Saved chat, or an empty one when nothing valid is stored. */
export function loadChat(): ChatMessage[] {
  try {
    const raw = window.localStorage.getItem(CHAT_KEY);
    if (!raw) return [];
    const data: unknown = JSON.parse(raw);
    if (!Array.isArray(data)) return [];
    return data
      .filter(isMessage)
      .slice(-MAX_STORED)
      .map((m) => {
        const readiness = parseReadiness(m.readiness);
        return { role: m.role, content: m.content, ...(Array.isArray(m.sources) ? { sources: m.sources.filter(isSource) } : {}), ...(readiness ? { readiness } : {}) };
      });
  } catch {
    return [];
  }
}

/** Keep the last 50 messages. Storage failures (quota, private mode) are ignored. */
export function saveChat(messages: ChatMessage[]): void {
  try {
    if (messages.length === 0) window.localStorage.removeItem(CHAT_KEY);
    else window.localStorage.setItem(CHAT_KEY, JSON.stringify(messages.slice(-MAX_STORED)));
  } catch {
    /* the chat still works for this session */
  }
}
